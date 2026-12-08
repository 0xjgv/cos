"""Covers `cos serve` (cos/serve.py): --host-only running the host's two Reason listeners and, after its first wait,
`cos doctor --alert`, none while the parts start, the process ending with exit 1 when a part stops, a second one
refused while one runs, the orchestrator also running the endpoint on port 19080
and restart-stale, the watchdog and promises each minute unless machine.json or the env switches one off."""

import contextlib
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


class SupervisedTests(unittest.TestCase):
    def test_the_env_overrides_machine_json_which_overrides_the_default_on(self):
        state = Path(tempfile.mkdtemp(prefix="cos supervised "))
        self.addCleanup(subprocess.run, ["rm", "-rf", str(state)])
        for env, value, want in ((None, None, (True, "default")),
                                 (None, "off", (False, "machine.json auto_restart")),
                                 (None, "on", (True, "machine.json auto_restart")),
                                 ("0", None, (False, "COS_AUTO_RESTART=0")),
                                 ("0", "on", (False, "COS_AUTO_RESTART=0")),
                                 ("1", "off", (True, "COS_AUTO_RESTART=1")),
                                 ("", "off", (False, "machine.json auto_restart"))):
            with self.subTest(env=env, value=value), mock.patch.dict(os.environ, {"COS_STATE": str(state)}):
                for key in ("LEDGER_DIR", "COS_AUTO_RESTART"):
                    os.environ.pop(key, None)
                if env is not None:
                    os.environ["COS_AUTO_RESTART"] = env
                (state / "machine.json").write_text(json.dumps({"reason": "air", "auto_restart": value}))
                self.assertEqual(serve.supervised("auto_restart"), want)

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
                                                                "auto_restart": "on"}))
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

    def test_each_loop_stamps_before_its_first_wait(self):
        """So a new cos serve's first doctor run reads its own stamps, not ones the last process left long ago."""
        for name, deadline, loop in (("doctor", "2700", serve.doctor),
                                     ("restart-stale", "900",
                                      lambda: serve.supervise("auto_restart", "restart-stale", "--auto"))):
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
        # The supervised loops' worker read: never this machine's rex-agents.
        (self.dir / "bin").mkdir()
        (self.dir / "bin" / "rex-agents").write_text(f'#!/bin/sh\necho "$*" >>"{self.dir}/rex-agents.log"\n'
                                                     'echo \'{"workers": []}\'\n')
        (self.dir / "bin" / "rex-agents").chmod(0o755)
        self.env = {k: v for k, v in os.environ.items() if k not in ("CLAUDE_CODE_SESSION_ID", "CLAUDECODE", "LEDGER_DIR", "LEDGER_AS",
                                                         "COS_AUTO_RESTART", "COS_AUTO_WATCHDOG", "COS_AUTO_PROMISES")}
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
        # Stamps no loop here renews, from loops older cos serves ran.
        (self.dir / "state/.sweeps").mkdir(parents=True)
        for name in ("canary", "merge-verified", "failover", "revive"):
            (self.dir / "state/.sweeps" / name).write_text("5400 0\n")
        proc = self.spawn(code="import sys; from cos import serve; serve.DOCTOR_FIRST_S = 1; "
                               "sys.exit(serve.main(['--host-only']))")
        wait_for(lambda: any(c.startswith("send --notify the-human cos doctor: machine.json names no orchestrator")
                             for c in self.calls()))
        wait_for(lambda: {"listen --as teammates", "listen --as cos-actions"}
                 <= {" ".join(c.split()[:3]) for c in self.calls()})
        self.assertIsNone(proc.poll())
        for name in ("canary", "merge-verified", "failover", "revive"):
            self.assertFalse((self.dir / "state/.sweeps" / name).exists(), f"{name}'s old stamp goes")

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

    def test_the_orchestrator_also_runs_the_endpoint(self):
        log = self.dir / "ran.log"
        want = ["doctor --alert", "endpoint 19080", "promises --auto", "watchdog --auto"]
        code = f"""import sys, threading, time, types
from pathlib import Path
from cos import serve, teammate
log = Path({str(log)!r})
def run(*args):
    with log.open("a") as f:
        f.write(" ".join(args) + "\\n")
    return 0
def endpoint(port):
    run("endpoint", str(port))
    while log.read_text().count("\\n") < {len(want)}:
        time.sleep(0.1)
    return 0
app = types.ModuleType("cos.durable.app")
app.serve = endpoint
sys.modules["cos.durable.app"] = app
serve.cos, serve.DOCTOR_FIRST_S = run, 0
teammate.host = lambda: threading.Event().wait()
sys.exit(serve.main([]))
"""
        self.env["COS_AUTO_RESTART"] = "0"
        # Stamps no loop here renews, from loops older cos serves ran.
        (self.dir / "state/.sweeps").mkdir(parents=True)
        for name in ("canary", "merge-verified", "failover", "revive"):
            (self.dir / "state/.sweeps" / name).write_text("5400 0\n")
        proc = self.spawn(code=code)
        _, err = proc.communicate(timeout=60)
        self.assertEqual((proc.returncode, err), (1, "cos serve: endpoint stopped (exit 0)\n"))
        self.assertEqual(sorted(log.read_text().splitlines()), want)
        for name in ("canary", "merge-verified", "failover", "revive"):
            self.assertFalse((self.dir / "state/.sweeps" / name).exists(), f"{name}'s old stamp goes")

    def test_the_orchestrator_starts_its_endpoint_when_its_stamps_cannot_be_removed(self):
        (self.dir / "state").mkdir()
        (self.dir / "state/.sweeps").write_text("not a directory")
        # The endpoint returns once each of the 4 loops has made its first stamp and printed its failure, so no
        # daemon thread holds stderr while the process exits, which aborts CPython.
        code = """import sys, threading, types
from cos import serve, teammate
stamped, stamp = threading.Semaphore(0), serve.stamp
def counted(name, deadline):
    stamp(name, deadline)
    stamped.release()
def endpoint(port):
    for _ in range(4):
        stamped.acquire()
    return 0
app = types.ModuleType("cos.durable.app")
app.serve = endpoint
sys.modules["cos.durable.app"] = app
serve.cos, serve.stamp = (lambda *args: 0), counted
teammate.host = lambda: threading.Event().wait()
sys.exit(serve.main([]))
"""
        proc = self.spawn(code=code)
        _, err = proc.communicate(timeout=60)
        self.assertEqual(proc.returncode, 1, err)
        self.assertIn("cos serve: endpoint stopped (exit 0)\n", err)
        self.assertEqual(err.count("cos serve: no stamp for "), 4, err)
        self.assertIn(f"cos serve: no stamp removed for canary: [Errno 20] Not a directory: "
                      f"'{self.dir / 'state/.sweeps/canary'}'\n", err)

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

    def test_restart_runs_by_default_and_machine_json_off_stops_it_at_its_next_tick(self):
        count = self.ticks()
        wait_for(lambda: count("restart-stale") >= 2)
        (self.dir / "state/machine.json").write_text(json.dumps({"reason": "air", "auto_restart": "off"}))
        time.sleep(0.5)
        stopped, promises = count("restart-stale"), count("promises")
        wait_for(lambda: count("promises") >= promises + 3)
        self.assertEqual(count("restart-stale"), stopped, "off in machine.json stops restart-stale with no restart")

    def test_the_watchdog_runs_each_tick_and_machine_json_off_stops_it_at_its_next_tick(self):
        count = self.ticks()
        wait_for(lambda: count("watchdog") >= 2)
        (self.dir / "state/machine.json").write_text(json.dumps({"reason": "air", "auto_watchdog": "off"}))
        time.sleep(0.5)
        stopped, promises = count("watchdog"), count("promises")
        wait_for(lambda: count("promises") >= promises + 3)
        self.assertEqual(count("watchdog"), stopped, "off in machine.json stops the watchdog with no restart")

    def test_promises_run_each_tick_and_machine_json_off_stops_them_at_their_next_tick(self):
        count = self.ticks()
        wait_for(lambda: count("promises") >= 2)
        (self.dir / "state/machine.json").write_text(json.dumps({"reason": "air", "auto_promises": "off"}))
        time.sleep(0.5)
        stopped, restarts = count("promises"), count("restart-stale")
        wait_for(lambda: count("restart-stale") >= restarts + 3)
        self.assertEqual(count("promises"), stopped, "off in machine.json stops promises with no restart")

    def landing(self, machine, *args, land_s=60, slow=0):
        """A cos serve whose cos commands log to ran.log, a `land --pass` taking slow seconds first, its minute loops
        ticking each 0.2 s, the endpoint and host waiting forever; machine.json is machine; the log's lines so far."""
        (self.dir / "state").mkdir(exist_ok=True)
        (self.dir / "state/machine.json").write_text(json.dumps(machine))
        log = self.dir / "ran.log"
        self.proc = self.spawn(code=f"""import sys, threading, time, types
from pathlib import Path
from cos import serve, teammate
def run(*args):
    with Path({str(log)!r}).open("a") as f:
        f.write(" ".join(args) + "\\n")
    if args[0] == "land":
        time.sleep({slow})
    return 0
app = types.ModuleType("cos.durable.app")
app.serve = lambda port: threading.Event().wait()
sys.modules["cos.durable.app"] = app
serve.cos, serve.DOCTOR_FIRST_S, serve.REVIVE_S, serve.LAND_S = run, 0, 0.2, {land_s}
teammate.host = lambda: threading.Event().wait()
sys.exit(serve.main({list(args)!r}))
""")
        return lambda: log.read_text().splitlines() if log.exists() else []

    ENROLLED = {"reason": "mini", "person": "p", "orchestrator": "p", "land_repos": {"0xjgv/cos": {
        "remote": "file:///r", "default": "main", "check": "true", "ledger": "/l/cos-cos"}}}

    def test_the_orchestrator_runs_a_land_pass_at_start_and_within_2_s_of_each_wake(self):
        lines = self.landing(self.ENROLLED)
        passes = lambda: lines().count("land --pass")
        wait_for(lambda: passes() == 1)
        time.sleep(2)
        self.assertEqual(passes(), 1, "no pass before LAND_S without a wake")
        wake = self.dir / "state/land/wake"
        wake.parent.mkdir(parents=True, exist_ok=True)
        for n in (2, 3):
            wake.touch()
            woke = time.monotonic()
            wait_for(lambda: passes() == n, timeout=5)
            self.assertLess(time.monotonic() - woke, 2)

    def test_a_long_land_pass_holds_no_other_loop(self):
        lines = self.landing(self.ENROLLED, slow=30)
        wait_for(lambda: "land --pass" in lines())
        promises = lines().count("promises --auto")
        wait_for(lambda: lines().count("promises --auto") >= promises + 5)
        self.assertEqual(lines().count("land --pass"), 1)

    def test_no_land_pass_under_host_only_off_the_orchestrator_or_with_no_land_repos(self):
        for machine, args in ((self.ENROLLED, ["--host-only"]), (dict(self.ENROLLED, orchestrator="q"), []),
                              ({k: v for k, v in self.ENROLLED.items() if k != "land_repos"}, [])):
            with self.subTest(machine=machine, args=args):
                (self.dir / "ran.log").unlink(missing_ok=True)
                lines = self.landing(machine, *args, land_s=0.2)
                wait_for(lambda: lines().count("promises --auto") >= 10)
                self.assertNotIn("land --pass", lines())
                self.assertIsNone(self.proc.poll(), "it ran its own loops, not another serve's")
                self.proc.kill()
                self.proc.communicate()

    def test_bad_usage(self):
        for args in (["--bogus"], ["--host-only", "x"]):
            got = subprocess.run([sys.executable, "-m", "cos.cli", "serve", *args], env=self.env, cwd=ROOT,
                                 capture_output=True, text=True)
            self.assertEqual((got.returncode, got.stderr), (2, "usage: cos serve [--host-only]\n"), args)


if __name__ == "__main__":
    unittest.main()
