"""Covers `cos serve` (cos/serve.py): --host-only running the host's two Reason listeners and, after its first wait,
`cos doctor --alert`, none while the parts start, the process ending with exit 1 when a part stops, a second one
refused while one runs, the orchestrator also running the endpoint on port 19080
and distill, and distill's weekend schedule on a fixed clock."""

import datetime
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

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
            self.assertEqual(serve.distill_due(now, last), due, (now, last))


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
                                                         "COS_AUTO_REVIVE", "COS_AUTO_RESTART")}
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
        proc = self.spawn(code="import sys; from cos import serve; serve.DOCTOR_FIRST_S = 1; "
                               "sys.exit(serve.main(['--host-only']))")
        wait_for(lambda: any(c.startswith("send --notify the-human cos doctor: machine.json names no orchestrator")
                             for c in self.calls()))
        wait_for(lambda: {"listen --as teammates", "listen --as cos-actions"}
                 <= {" ".join(c.split()[:3]) for c in self.calls()})
        self.assertIsNone(proc.poll())
        self.assertFalse((self.dir / "state/.distill-ran").exists())
        time.sleep(2)
        self.assertFalse((self.dir / "rex-agents.log").exists(),
                         "cos revive --auto and cos restart-stale --auto run only with COS_AUTO_REVIVE=1 and COS_AUTO_RESTART=1")

    def test_cos_auto_revive_1_runs_cos_revive_auto(self):
        self.env["COS_AUTO_REVIVE"] = "1"
        proc = self.spawn(code="import sys; from cos import serve; serve.DOCTOR_FIRST_S = 1; "
                               "sys.exit(serve.main(['--host-only']))")
        wait_for(lambda: (self.dir / "rex-agents.log").exists())
        self.assertIn("status --all", (self.dir / "rex-agents.log").read_text())
        self.assertIsNone(proc.poll())

    def test_cos_auto_restart_1_runs_cos_restart_stale_auto(self):
        self.env["COS_AUTO_RESTART"] = "1"
        proc = self.spawn(code="import sys; from cos import serve; serve.DOCTOR_FIRST_S = 1; "
                               "sys.exit(serve.main(['--host-only']))")
        wait_for(lambda: (self.dir / "rex-agents.log").exists())
        self.assertIn("status --all", (self.dir / "rex-agents.log").read_text())
        self.assertFalse((self.dir / "state/.sessions/revives.json").exists(), "restart-stale alone, not revive")
        self.assertIsNone(proc.poll())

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
    while log.read_text().count("\\n") < 4 or not (stamp.exists() and stamp.read_text().endswith("\\n")):
        time.sleep(0.1)
    return 0
app = types.ModuleType("cos.durable.app")
app.serve = endpoint
sys.modules["cos.durable.app"] = app
serve.cos, serve.distill_due, serve.DOCTOR_FIRST_S = run, lambda now, last: last == "", 0
teammate.host = lambda: threading.Event().wait()
sys.exit(serve.main([]))
"""
        self.env["COS_AUTO_REVIVE"] = "1"
        proc = self.spawn(code=code)
        _, err = proc.communicate(timeout=60)
        self.assertEqual((proc.returncode, err), (1, "cos serve: endpoint stopped (exit 0)\n"))
        self.assertEqual(sorted(log.read_text().splitlines()), ["distill", "doctor --alert", "endpoint 19080", "revive --auto"])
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

    def test_bad_usage(self):
        for args in (["--bogus"], ["--host-only", "x"]):
            got = subprocess.run([sys.executable, "-m", "cos.cli", "serve", *args], env=self.env, cwd=ROOT,
                                 capture_output=True, text=True)
            self.assertEqual((got.returncode, got.stderr), (2, "usage: cos serve [--host-only]\n"), args)


if __name__ == "__main__":
    unittest.main()
