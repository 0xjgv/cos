import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

# A chief's shell exports these; no test may inherit them (make test leaks them on purpose).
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


if __name__ == "__main__":
    unittest.main()
