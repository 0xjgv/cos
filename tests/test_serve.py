"""Covers `cos serve` (cos/serve.py): --host-only running the host's two Reason listeners and, after its first wait,
`cos doctor --alert`, none while the parts start, the process ending with exit 1 when a part stops, a second one
refused while one runs, the orchestrator also running the endpoint on port 19080
and distill, revive, restart-stale and the watchdog each minute unless machine.json or the env switches one off, and
distill's weekend schedule on a fixed clock, stamped only on a good run, a failed day retried at most 3 times."""

import contextlib
import datetime
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cos import serve  # noqa: E402
import reaper  # noqa: E402


def wait_for(check, timeout=30):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if got := check():
            return got
        time.sleep(0.2)
    raise AssertionError("timed out")


class ScheduleTests(unittest.TestCase):
    def test_distill_runs_on_saturday_and_sunday_from_ten_once_a_day(self):
        sat, sun = datetime.date(2026, 11, 28), datetime.date(2026, 11, 29)
        at = lambda day, hour, minute=0: datetime.datetime.combine(day, datetime.time(hour, minute))
        for now, last, due in ((at(sat, 9, 59), "", False), (at(sat, 10), "", True), (at(sat, 23), "", True),
                               (at(sat, 11), sat.isoformat(), False), (at(sun, 10), sat.isoformat(), True),
                               (at(sun, 12), sun.isoformat(), False), (at(sun + datetime.timedelta(days=1), 10), "", False),
                               (at(sat - datetime.timedelta(days=1), 18), "", False)):
            self.assertEqual(serve.distill_due(now, last, None), due, (now, last))

    def test_a_failed_day_runs_again_an_hour_after_its_last_attempt_at_most_three_times(self):
        sat, sun = datetime.date(2026, 11, 28), datetime.date(2026, 11, 29)
        at = lambda day, hour, minute=0: datetime.datetime.combine(day, datetime.time(hour, minute))
        for now, failed, due in ((at(sat, 10, 59), ("2026-11-28", 1, at(sat, 10)), False),
                                 (at(sat, 11), ("2026-11-28", 1, at(sat, 10)), True),
                                 (at(sat, 12), ("2026-11-28", 2, at(sat, 11)), True),
                                 (at(sat, 23), ("2026-11-28", 3, at(sat, 12)), False),
                                 (at(sun, 10), ("2026-11-28", 3, at(sat, 12)), True),
                                 (at(sun, 10, 30), ("2026-11-29", 1, at(sun, 10)), False)):
            self.assertEqual(serve.distill_due(now, "2026-11-21", failed), due, (now, failed))


class DistillLoopTests(unittest.TestCase):
    def test_only_a_good_run_stamps_the_day_and_a_failed_one_counts_its_attempts_that_day(self):
        state = Path(tempfile.mkdtemp(prefix="cos distill "))
        self.addCleanup(subprocess.run, ["rm", "-rf", str(state)])
        (state / ".distill-failed").write_text("2026-11-28 3\n")
        seen, codes = [], [1, 1, 0]

        def due(now, last, failed):
            seen.append((last, failed and failed[:2]))
            return True
        with mock.patch.object(serve, "cos", side_effect=lambda *args: codes.pop(0) if args == ("distill",) else 0), \
                mock.patch.object(serve, "distill_due", due), \
                mock.patch.object(serve.time, "sleep", side_effect=[None, None, Stop]), \
                mock.patch.dict(os.environ, {"COS_STATE": str(state)}), self.assertRaises(Stop):
            serve.distill()
        today = datetime.date.today().isoformat()
        self.assertEqual(seen, [("", ("2026-11-28", 3)), ("", (today, 1)), ("", (today, 2))],
                         "a new day counts from 1")
        self.assertEqual((state / ".distill-ran").read_text(), today + "\n")
        self.assertFalse((state / ".distill-failed").exists(), "a good run clears the failed day")

    def test_the_weekly_decisions_report_runs_before_distill_on_its_schedule(self):
        state = Path(tempfile.mkdtemp(prefix="cos distill "))
        self.addCleanup(subprocess.run, ["rm", "-rf", str(state)])
        fri, sat = datetime.datetime(2026, 11, 27, 18), datetime.datetime(2026, 11, 28, 10)
        clock, ran = [fri, sat, sat], []

        class Clock(datetime.datetime):
            @classmethod
            def now(cls, tz=None):
                return clock.pop(0)
        with mock.patch.object(serve, "cos", side_effect=lambda *args: ran.append(args) or 0), \
                mock.patch.object(serve.datetime, "datetime", Clock), \
                mock.patch.object(serve.time, "sleep", side_effect=[None, None, Stop]), \
                mock.patch.dict(os.environ, {"COS_STATE": str(state)}), self.assertRaises(Stop):
            serve.distill()
        # nothing on Friday; Saturday 10:00 runs the report, then distill; the stamped day runs neither again
        self.assertEqual(ran, [("improve", "decisions"), ("distill",)])


class SupervisedTests(unittest.TestCase):
    def test_the_env_overrides_machine_json_which_overrides_the_default_on(self):
        state = Path(tempfile.mkdtemp(prefix="cos supervised "))
        self.addCleanup(subprocess.run, ["rm", "-rf", str(state)])
        for env, value, want in ((None, None, (True, "default")),
                                 (None, "off", (False, "machine.json auto_revive")),
                                 (None, "on", (True, "machine.json auto_revive")),
                                 ("0", None, (False, "COS_AUTO_REVIVE=0")),
                                 ("0", "on", (False, "COS_AUTO_REVIVE=0")),
                                 ("1", "off", (True, "COS_AUTO_REVIVE=1")),
                                 ("", "off", (False, "machine.json auto_revive"))):
            with self.subTest(env=env, value=value), mock.patch.dict(os.environ, {"COS_STATE": str(state)}):
                for key in ("LEDGER_DIR", "COS_AUTO_REVIVE"):
                    os.environ.pop(key, None)
                if env is not None:
                    os.environ["COS_AUTO_REVIVE"] = env
                (state / "machine.json").write_text(json.dumps({"reason": "air", "auto_revive": value}))
                self.assertEqual(serve.supervised("auto_revive"), want)

    def test_the_watchdog_reads_cos_auto_watchdog_and_machine_json_auto_watchdog(self):
        state = Path(tempfile.mkdtemp(prefix="cos supervised "))
        self.addCleanup(subprocess.run, ["rm", "-rf", str(state)])
        for env, value, want in ((None, None, (True, "default")),
                                 (None, "off", (False, "machine.json auto_watchdog")),
                                 ("0", "on", (False, "COS_AUTO_WATCHDOG=0")),
                                 ("1", "off", (True, "COS_AUTO_WATCHDOG=1"))):
            with self.subTest(env=env, value=value), mock.patch.dict(os.environ, {"COS_STATE": str(state)}):
                for key in ("LEDGER_DIR", "COS_AUTO_WATCHDOG"):
                    os.environ.pop(key, None)
                if env is not None:
                    os.environ["COS_AUTO_WATCHDOG"] = env
                (state / "machine.json").write_text(json.dumps({"reason": "air", "auto_watchdog": value,
                                                                "auto_revive": "on"}))
                self.assertEqual(serve.supervised("auto_watchdog"), want)


class Stop(Exception):
    pass


class SweepStampTests(unittest.TestCase):
    """One pass of a loop, its sleeps patched: the second sleep, after the pass, ends it."""

    def setUp(self):
        self.state = Path(tempfile.mkdtemp(prefix="cos sweeps "))
        self.addCleanup(subprocess.run, ["rm", "-rf", str(self.state)])
        self.ran = []
        for patch in (mock.patch.object(serve, "cos", side_effect=lambda *args: self.ran.append(args) or 0),
                      mock.patch.object(serve.time, "sleep", side_effect=[None, Stop]),
                      mock.patch.dict(os.environ, {"COS_STATE": str(self.state)})):
            patch.start()
            self.addCleanup(patch.stop)

    def stamp(self, name):
        """The deadline a loop's stamp holds, and how long ago its uptime and its mtime say the pass was."""
        path = self.state / ".sweeps" / name
        deadline, at = path.read_text().split()
        return deadline, serve.uptime() - float(at), time.time() - path.stat().st_mtime

    def test_a_supervised_pass_stamps_its_deadline_switched_on_or_off(self):
        for env, ran in (("1", [("restart-stale", "--auto")]), ("0", [])):
            with self.subTest(env=env), mock.patch.dict(os.environ, {"COS_AUTO_RESTART": env}):
                serve.time.sleep.side_effect = [None, Stop]
                self.ran.clear()
                (self.state / ".sweeps/restart-stale").unlink(missing_ok=True)
                with self.assertRaises(Stop):
                    serve.supervise("auto_restart", "restart-stale", "--auto")
                self.assertEqual(self.ran, ran)
                deadline, up, age = self.stamp("restart-stale")
                self.assertEqual(deadline, "900")
                self.assertTrue(0 <= up < 5 and age < 5, (up, age))

    def test_a_doctor_pass_stamps_its_deadline(self):
        with self.assertRaises(Stop):
            serve.doctor()
        self.assertEqual(self.ran, [("doctor", "--alert")])
        self.assertEqual(self.stamp("doctor")[0], "2700")

    def test_a_canary_pass_runs_unless_machine_json_switches_it_off_and_its_stamp_outlasts_a_pass(self):
        for key in ("LEDGER_DIR", "COS_AUTO_CANARY"):
            os.environ.pop(key, None)
        for value, ran in ((None, 1), ("off", 0)):
            with self.subTest(value=value), mock.patch.object(serve, "canary_pass") as canary_pass:
                (self.state / "machine.json").write_text(json.dumps({"reason": "air", "auto_canary": value}))
                serve.time.sleep.side_effect = [None, Stop]
                with self.assertRaises(Stop):
                    serve.canary()
                self.assertEqual(canary_pass.call_count, ran)
                self.assertEqual(self.stamp("canary")[0], "5400", "twice the wait plus the pass's limit")

    def test_each_loop_stamps_before_its_first_wait(self):
        """So a new cos serve's first doctor run reads its own stamps, not ones the last process left long ago."""
        for name, deadline, loop in (("doctor", "2700", serve.doctor),
                                     ("revive", "900", lambda: serve.supervise("auto_revive", "revive", "--auto"))):
            with self.subTest(name=name):
                serve.time.sleep.side_effect = [Stop]
                with self.assertRaises(Stop):
                    loop()
                self.assertEqual(self.ran, [])
                got, up, age = self.stamp(name)
                self.assertEqual(got, deadline)
                self.assertTrue(0 <= up < 5 and age < 5, (up, age))

    def test_a_failed_stamp_prints_one_line_and_the_loop_goes_on(self):
        (self.state / ".sweeps").write_text("not a directory")
        err = io.StringIO()
        with self.assertRaises(Stop), contextlib.redirect_stderr(err):
            serve.doctor()
        self.assertEqual(self.ran, [("doctor", "--alert")])
        lines = err.getvalue().splitlines()
        self.assertEqual(len(lines), 2, "one per stamp: before the first wait and after the pass")
        self.assertTrue(all(line.startswith("cos serve: no stamp for doctor: ") for line in lines), lines)


class ServeTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="cos serve "))
        self.addCleanup(subprocess.run, ["rm", "-rf", str(self.dir)])
        reason = self.dir / "reason-network"
        reason.write_text(f'#!/bin/sh\necho "$*" >>"{self.dir}/reason.log"\ncase $1 in\n'
                          f'  team) [ -e "{self.dir}/team-fails" ] && exit 1; echo \'{{"machine": "air", "members": []}}\';;\n'
                          '  who) echo \'{"person": "the-human", "sessions": []}\';;\n'
                          '  listen) sleep 30;;\nesac\n')
        reason.chmod(0o755)
        # revive --auto's worker read: never this machine's rex-agents.
        (self.dir / "bin").mkdir()
        (self.dir / "bin" / "rex-agents").write_text(f'#!/bin/sh\necho "$*" >>"{self.dir}/rex-agents.log"\n'
                                                     'echo \'{"workers": []}\'\n')
        (self.dir / "bin" / "rex-agents").chmod(0o755)
        self.env = {k: v for k, v in os.environ.items() if k not in ("CLAUDE_CODE_SESSION_ID", "CLAUDECODE", "LEDGER_DIR", "LEDGER_AS",
                                                         "COS_AUTO_REVIVE", "COS_AUTO_RESTART", "COS_AUTO_WATCHDOG",
                                                         "COS_AUTO_FAILOVER", "COS_AUTO_CANARY", "COS_AUTO_PROMISES",
                                                         "COS_AUTO_MERGE")}
        self.env.update(PATH=f"{self.dir / 'bin'}:{os.environ['PATH']}",
                        REASON_NETWORK=str(reason), COS_STATE=str(self.dir / "state"), HOME=str(self.dir / "home"),
                        PYTHONPATH=str(ROOT))

    def calls(self):
        log = self.dir / "reason.log"
        return log.read_text().splitlines() if log.exists() else []

    def spawn(self, *args, code=None):
        code = code or f"import sys; from cos import serve; sys.exit(serve.main({list(args)!r}))"
        group = reaper.start()
        self.addCleanup(reaper.stop, group)
        proc = subprocess.Popen([sys.executable, "-c", code], env=self.env, cwd=self.dir, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True, stdin=subprocess.DEVNULL,
                                process_group=group.pid)
        self.addCleanup(lambda: proc.poll() is None and (proc.kill(), proc.communicate()))
        return proc

    def test_host_only_runs_the_host_and_the_doctor_and_keeps_running(self):
        # The canary's and the merger's stamps from when this machine was the orchestrator, which no loop here renews.
        (self.dir / "state/.sweeps").mkdir(parents=True)
        for name in ("canary", "merge-verified"):
            (self.dir / "state/.sweeps" / name).write_text("5400 0\n")
        proc = self.spawn(code="import sys; from cos import serve; serve.DOCTOR_FIRST_S = 1; "
                               "sys.exit(serve.main(['--host-only']))")
        wait_for(lambda: any(c.startswith("send --notify the-human cos doctor: machine.json names no orchestrator")
                             for c in self.calls()))
        wait_for(lambda: {"listen --as teammates", "listen --as cos-actions"}
                 <= {" ".join(c.split()[:3]) for c in self.calls()})
        self.assertIsNone(proc.poll())
        self.assertFalse((self.dir / "state/.distill-ran").exists())
        for name in ("canary", "merge-verified"):
            self.assertFalse((self.dir / "state/.sweeps" / name).exists(),
                             f"{name} runs only on the orchestrator, and its old stamp goes")

    def test_a_restart_runs_no_doctor_while_the_parts_start(self):
        proc = self.spawn("--host-only")
        wait_for(lambda: {"listen --as teammates", "listen --as cos-actions"}
                 <= {" ".join(c.split()[:3]) for c in self.calls()})
        time.sleep(2)
        self.assertEqual([c for c in self.calls() if c.startswith("send")], [])
        self.assertIsNone(proc.poll())

    def test_a_part_that_stops_ends_the_process_with_exit_1(self):
        (self.dir / "team-fails").touch()
        proc = self.spawn("--host-only")
        _, err = proc.communicate(timeout=60)
        self.assertEqual(proc.returncode, 1)
        self.assertIn("cos serve: host stopped (exit 1)\n", err)

    def test_the_orchestrator_also_runs_the_endpoint_and_distill(self):
        log = self.dir / "ran.log"
        code = f"""import sys, threading, time, types
from pathlib import Path
from cos import serve, teammate
log, stamp = Path({str(log)!r}), Path({str(self.dir / "state/.distill-ran")!r})
def run(*args):
    with log.open("a") as f:
        f.write(" ".join(args) + "\\n")
    return 0
def endpoint(port):
    run("endpoint", str(port))
    while log.read_text().count("\\n") < 9 or not (stamp.exists() and stamp.read_text().endswith("\\n")):
        time.sleep(0.1)
    return 0
app = types.ModuleType("cos.durable.app")
app.serve = endpoint
sys.modules["cos.durable.app"] = app
serve.cos, serve.distill_due, serve.DOCTOR_FIRST_S = run, lambda now, last, failed: last == "", 0
serve.canary_pass = lambda: run("canary")
teammate.host = lambda: threading.Event().wait()
sys.exit(serve.main([]))
"""
        self.env["COS_AUTO_RESTART"] = "0"
        proc = self.spawn(code=code)
        _, err = proc.communicate(timeout=60)
        self.assertEqual((proc.returncode, err), (1, "cos serve: endpoint stopped (exit 0)\n"))
        self.assertEqual(sorted(log.read_text().splitlines()),
                         ["canary", "distill", "doctor --alert", "endpoint 19080", "failover --auto", "improve decisions",
                          "merge-verified --auto", "promises --auto", "revive --auto", "watchdog --auto"])
        self.assertEqual((self.dir / "state/.distill-ran").read_text(), datetime.date.today().isoformat() + "\n")

    def test_a_second_serve_exits_while_one_runs_and_a_killed_one_frees_the_lock(self):
        listening = lambda: {"listen --as teammates", "listen --as cos-actions"} <= {" ".join(c.split()[:3])
                                                                                     for c in self.calls()}
        first = self.spawn("--host-only")
        wait_for(listening)
        second = self.spawn("--host-only")
        _, err = second.communicate(timeout=30)
        self.assertEqual((second.returncode, err),
                         (1, f"cos serve: another cos serve holds {self.dir / 'state/serve.lock'}\n"))
        self.assertIsNone(first.poll())
        first.kill()
        first.communicate()
        (self.dir / "reason.log").unlink()
        third = self.spawn("--host-only")
        wait_for(listening)
        self.assertIsNone(third.poll())

    def ticks(self):
        """A --host-only serve whose cos commands log to ran.log, ticking each 0.2 s; its log's lines so far."""
        log = self.dir / "ran.log"
        self.spawn(code=f"""import sys, threading
from pathlib import Path
from cos import serve, teammate
def run(*args):
    with Path({str(log)!r}).open("a") as f:
        f.write(" ".join(args) + "\\n")
    return 0
serve.cos, serve.DOCTOR_FIRST_S, serve.REVIVE_S = run, 0, 0.2
teammate.host = lambda: threading.Event().wait()
sys.exit(serve.main(["--host-only"]))
""")
        return lambda part: log.read_text().count(part + " --auto\n") if log.exists() else 0

    def test_revive_and_restart_run_by_default_and_machine_json_off_stops_one_at_its_next_tick(self):
        count = self.ticks()
        wait_for(lambda: count("revive") >= 2 and count("restart-stale") >= 2)
        machine = self.dir / "state/machine.json"
        machine.write_text(json.dumps({"reason": "air", "auto_revive": "off"}))
        time.sleep(0.5)
        stopped = count("revive")
        restarts = count("restart-stale")
        wait_for(lambda: count("restart-stale") >= restarts + 3)
        self.assertEqual(count("revive"), stopped, "off in machine.json stops revive with no restart")
        machine.write_text(json.dumps({"reason": "air", "auto_revive": "on", "auto_restart": "off"}))
        wait_for(lambda: count("revive") >= stopped + 3)
        time.sleep(0.5)
        restarts = count("restart-stale")
        wait_for(lambda: count("revive") >= stopped + 6)
        self.assertEqual(count("restart-stale"), restarts, "off in machine.json stops restart-stale too")

    def test_the_watchdog_runs_each_tick_and_machine_json_off_stops_it_at_its_next_tick(self):
        count = self.ticks()
        wait_for(lambda: count("watchdog") >= 2)
        (self.dir / "state/machine.json").write_text(json.dumps({"reason": "air", "auto_watchdog": "off"}))
        time.sleep(0.5)
        stopped, revives = count("watchdog"), count("revive")
        wait_for(lambda: count("revive") >= revives + 3)
        self.assertEqual(count("watchdog"), stopped, "off in machine.json stops the watchdog with no restart")

    def test_failover_runs_each_tick_and_machine_json_off_stops_it_at_its_next_tick(self):
        count = self.ticks()
        wait_for(lambda: count("failover") >= 2)
        (self.dir / "state/machine.json").write_text(json.dumps({"reason": "air", "auto_failover": "off"}))
        time.sleep(0.5)
        stopped, revives = count("failover"), count("revive")
        wait_for(lambda: count("revive") >= revives + 3)
        self.assertEqual(count("failover"), stopped, "off in machine.json stops failover with no restart")

    def test_promises_run_each_tick_and_machine_json_off_stops_them_at_their_next_tick(self):
        count = self.ticks()
        wait_for(lambda: count("promises") >= 2)
        (self.dir / "state/machine.json").write_text(json.dumps({"reason": "air", "auto_promises": "off"}))
        time.sleep(0.5)
        stopped, revives = count("promises"), count("revive")
        wait_for(lambda: count("revive") >= revives + 3)
        self.assertEqual(count("promises"), stopped, "off in machine.json stops promises with no restart")

    def test_bad_usage(self):
        for args in (["--bogus"], ["--host-only", "x"]):
            got = subprocess.run([sys.executable, "-m", "cos.cli", "serve", *args], env=self.env, cwd=ROOT,
                                 capture_output=True, text=True)
            self.assertEqual((got.returncode, got.stderr), (2, "usage: cos serve [--host-only]\n"), args)


if __name__ == "__main__":
    unittest.main()
