import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

for _key in ("COS_CHIEF_TOKEN", "LEDGER_DIR", "LEDGER_AS"):
    os.environ.pop(_key, None)


ROOT = Path(__file__).resolve().parents[1]
LOCK = ROOT / "cos" / "bin" / "cos-heartbeat-owner.py"


class OwnerTests(unittest.TestCase):
    def test_worker_keeps_lease_after_supervisor_is_killed(self):
        with tempfile.TemporaryDirectory(prefix="heartbeat crash ") as folder:
            root = Path(folder)
            worker = root / "worker.sh"
            worker.write_text('echo ready\nread -r answer\n')
            env = dict(os.environ, LEDGER_DIR=str(root / "ledger"))
            command = ["python3", str(LOCK), str(worker)]
            first = subprocess.Popen(command, env=env, stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            try:
                self.assertEqual(first.stdout.readline(), "ready\n")
                first.kill()
                first.wait(timeout=5)
                duplicate = subprocess.run(command, input="done\n", env=env,
                                           capture_output=True, text=True)
                self.assertEqual(duplicate.returncode, 1, duplicate.stderr)
            finally:
                first.communicate("done\n", timeout=5)
            restarted = subprocess.run(command, input="done\n", env=env,
                                       capture_output=True, text=True, check=True)
            self.assertEqual(restarted.stdout, "ready\n")

    def test_one_owner_per_ledger_releases_on_exit(self):
        with tempfile.TemporaryDirectory(prefix="heartbeat owner ") as folder:
            root = Path(folder)
            worker = root / "worker.sh"
            worker.write_text('echo ready\nread -r answer\n')
            env = dict(os.environ, LEDGER_DIR=str(root / "ledger"))
            command = ["python3", str(LOCK), str(worker)]
            first = subprocess.Popen(command, env=env, stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            try:
                self.assertEqual(first.stdout.readline(), "ready\n")
                duplicate = subprocess.run(command, env=env, capture_output=True, text=True)
                self.assertEqual(duplicate.returncode, 1, duplicate.stderr)
                self.assertIn("already running", duplicate.stderr)
                status = subprocess.run(command + ["--owner"], env=env,
                                        capture_output=True, text=True, check=True)
                owner = json.loads(status.stdout)
                self.assertTrue(owner["running"])
                self.assertEqual(owner["pid"], first.pid)
                self.assertEqual(owner["ledger"], str((root / "ledger").resolve()))
                other = dict(env, LEDGER_DIR=str(root / "other"))
                independent = subprocess.run(command, input="done\n", env=other,
                                             capture_output=True, text=True, check=True)
                self.assertEqual(independent.stdout, "ready\n")
            finally:
                first.communicate("done\n", timeout=5)
            stopped = subprocess.run(command + ["--owner"], env=env,
                                     capture_output=True, text=True, check=True)
            self.assertFalse(json.loads(stopped.stdout)["running"])
            restart = subprocess.run(command, input="done\n", env=env,
                                     capture_output=True, text=True, check=True)
            self.assertEqual(restart.stdout, "ready\n")

    def test_a_stop_returns_only_once_the_whole_worker_has_let_the_lease_go(self):
        # cos-heartbeat runs heartbeat.py without exec, so a TERM kills its bash at once while heartbeat.py unwinds.
        with tempfile.TemporaryDirectory(prefix="heartbeat stop ") as folder:
            root = Path(folder)
            worker = root / "worker.sh"
            worker.write_text("python3 -c 'import signal, sys, time\n"
                              "signal.signal(signal.SIGTERM, lambda *_: (time.sleep(1), sys.exit(143)))\n"
                              "print(\"ready\", flush=True)\ntime.sleep(60)'\n")
            env = dict(os.environ, LEDGER_DIR=str(root / "ledger"))
            command = ["python3", str(LOCK), str(worker)]
            first = subprocess.Popen(command, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            self.assertEqual(first.stdout.readline(), "ready\n")
            first.terminate()
            first.wait(timeout=10)  # not communicate(): heartbeat.py holds the pipes, so EOF would wait for it too
            status = subprocess.run(command + ["--owner"], env=env, capture_output=True, text=True, check=True)
            first.communicate(timeout=10)
            self.assertFalse(json.loads(status.stdout)["running"])

    def test_a_stop_returns_when_only_a_zombie_is_left_in_the_worker(self):
        # A parent outside the worker's group never reaps its child, as a container's PID 1 may not.
        with tempfile.TemporaryDirectory(prefix="heartbeat zombie ") as folder:
            root = Path(folder)
            worker = root / "worker.sh"
            worker.write_text("python3 -c 'import os, sys, time\n"
                              "r, w = os.pipe()\n"
                              "parent = os.fork()\n"
                              "if parent == 0:\n"
                              "    if os.fork() == 0:\n"
                              "        os._exit(0)\n"
                              "    os.setpgid(0, 0)\n"
                              "    os.write(w, b\"x\")\n"
                              "    null = os.open(os.devnull, os.O_RDWR)\n"
                              "    for fd in (0, 1, 2):\n"
                              "        os.dup2(null, fd)\n"
                              "    os.closerange(3, 1024)\n"
                              "    time.sleep(60)\n"
                              "    os._exit(0)\n"
                              "os.read(r, 1)\n"
                              "print(parent, flush=True)\n"
                              "time.sleep(60)'\n")
            env = dict(os.environ, LEDGER_DIR=str(root / "ledger"))
            command = ["python3", str(LOCK), str(worker)]
            first = subprocess.Popen(command, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            parent = int(first.stdout.readline())
            try:
                first.terminate()
                _, err = first.communicate(timeout=15)
                status = subprocess.run(command + ["--owner"], env=env, capture_output=True, text=True, check=True)
            finally:
                os.kill(parent, 9)
            self.assertEqual((first.returncode, err), (143, ""))
            self.assertFalse(json.loads(status.stdout)["running"])


if __name__ == "__main__":
    unittest.main()
