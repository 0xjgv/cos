import json
import os
from pathlib import Path
import signal
import subprocess
import tempfile
import time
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


# A stand-in heartbeat named like the real one (ensure kills only cos-heartbeat
# processes): it touches the beat each 0.1 s while $LEDGER_DIR/healthy exists,
# and counts its starts in $LEDGER_DIR/starts.
FAKE = """
echo started >>"$LEDGER_DIR/starts"
env >"$LEDGER_DIR/env"
while :; do
  [ -e "$LEDGER_DIR/healthy" ] && touch "$LEDGER_DIR/heartbeat.beat"
  sleep 0.1
done
"""


def wait_for_file(path, seconds=5):
    deadline = time.monotonic() + seconds
    while not path.exists() or not path.stat().st_size:
        if time.monotonic() > deadline:
            return False
        time.sleep(0.05)
    return True


class EnsureTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="heartbeat ensure ")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.worker = self.root / "cos-heartbeat"
        self.worker.write_text(FAKE)
        self.ledger = self.root / "ledger"
        self.env = dict(os.environ, LEDGER_DIR=str(self.ledger), COS_HEARTBEAT_INTERVAL="1")
        self.addCleanup(self.kill_owner)

    def run_lock(self, *args, env=None):
        return subprocess.run(["python3", str(LOCK), str(self.worker), *args], env=env or self.env,
                              capture_output=True, text=True, timeout=30)

    def owner(self):
        return json.loads(self.run_lock("--owner").stdout)

    def kill_owner(self):
        owner = self.owner()
        if owner["running"]:
            for pid, kill in ((owner.get("worker"), os.killpg), (owner.get("pid"), os.kill)):
                try:
                    kill(pid, signal.SIGKILL)
                except (ProcessLookupError, TypeError):
                    pass

    def alive(self, pid):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        return subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True,
                              text=True).stdout.strip()[:1] not in ("", "Z")

    def test_second_ensure_is_a_no_op_and_the_heartbeat_outlives_its_starter(self):
        self.ledger.mkdir()
        (self.ledger / "healthy").touch()
        first = self.run_lock("--ensure")
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertIn("started, pid", first.stdout)
        owner = self.owner()
        self.assertTrue(owner["running"])
        # The process that ran ensure has exited; the heartbeat runs on in its own session.
        self.assertNotEqual(os.getsid(owner["pid"]), os.getsid(0))
        time.sleep(0.5)
        second = self.run_lock("--ensure")
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertIn(f"running, pid {owner['pid']}", second.stdout)
        self.assertEqual(self.owner()["pid"], owner["pid"])
        self.assertEqual((self.ledger / "starts").read_text(), "started\n")

    def test_the_heartbeat_does_not_carry_its_starters_identity(self):
        env = dict(self.env, CLAUDE_CODE_SESSION_ID="starter", CODEX_THREAD_ID="t", CLAUDECODE="1",
                   REX_SESSION="session:s", REX_BLOCK="block:b", LEDGER_AS="lead-x", COS_CHIEF_TOKEN="tok",
                   REASON_NETWORK_AGENT="claude-code", REASON_NETWORK_SESSION="starter")
        got = self.run_lock("--ensure", env=env)
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertTrue(wait_for_file(self.ledger / "env"))
        seen = dict(line.split("=", 1) for line in (self.ledger / "env").read_text().splitlines() if "=" in line)
        for key in ("CLAUDE_CODE_SESSION_ID", "CODEX_THREAD_ID", "CLAUDECODE", "REX_SESSION", "REX_BLOCK",
                    "LEDGER_AS", "COS_CHIEF_TOKEN", "REASON_NETWORK_AGENT", "REASON_NETWORK_SESSION"):
            self.assertNotIn(key, seen)
        self.assertEqual(seen["LEDGER_DIR"], str(self.ledger.resolve()))
        self.assertIsNone(self.owner().get("session"))

    def test_wedged_owner_is_replaced(self):
        first = self.run_lock("--ensure")
        self.assertEqual(first.returncode, 0, first.stderr)
        old = self.owner()
        # No beat for 3 intervals (3 s) is wedged.
        time.sleep(3.3)
        second = self.run_lock("--ensure")
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertIn(f"wedged", second.stdout)
        self.assertIn("started, pid", second.stdout)
        new = self.owner()
        self.assertTrue(new["running"])
        self.assertNotEqual(new["pid"], old["pid"])
        self.assertFalse(self.alive(old["pid"]))
        self.assertFalse(self.alive(old["worker"]))
        self.assertEqual((self.ledger / "starts").read_text(), "started\nstarted\n")

    def test_an_orphaned_stopped_heartbeat_holding_the_lease_is_replaced(self):
        # The worker's heartbeat.py outlives its Bash parent and supervisor, stopped, still
        # holding the lease; the recorded pids are dead. Ensure finds it by the lock file.
        child = self.root / "heartbeat.py"
        child.write_text('echo $$ >"$LEDGER_DIR/child"; while :; do sleep 0.1; done\n')
        self.worker.write_text(f'bash "{child}" &\nwait\n')
        first = self.run_lock("--ensure")
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertTrue(wait_for_file(self.ledger / "child"))
        orphan = int((self.ledger / "child").read_text())
        old = self.owner()
        os.kill(old["worker"], signal.SIGKILL)
        os.kill(old["pid"], signal.SIGKILL)
        os.kill(orphan, signal.SIGSTOP)
        time.sleep(0.3)
        self.assertTrue(self.owner()["running"])  # the orphan holds the lease
        time.sleep(3.2)
        self.worker.write_text(FAKE)
        second = self.run_lock("--ensure")
        self.assertEqual(second.returncode, 0, second.stdout + second.stderr)
        self.assertIn("started, pid", second.stdout)
        self.assertFalse(self.alive(orphan))

    def test_concurrent_ensures_start_one(self):
        self.ledger.mkdir()
        (self.ledger / "healthy").touch()
        command = ["python3", str(LOCK), str(self.worker), "--ensure"]
        runs = [subprocess.Popen(command, env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                 text=True) for _ in range(4)]
        outs = [run.communicate(timeout=30) for run in runs]
        self.assertEqual([run.returncode for run in runs], [0] * 4, outs)
        self.assertEqual(sum("started, pid" in out for out, _ in outs), 1, outs)
        self.assertEqual((self.ledger / "starts").read_text(), "started\n")

    def test_all_ensures_ledgers_with_open_tasks(self):
        state = self.root / "state"
        for name in ("open", "asked", "closed"):
            (state / name).mkdir(parents=True)
            (state / name / "events.jsonl").touch()
            (state / name / "healthy").touch()
        (state / "plain").mkdir()
        bin_dir = self.root / "bin"
        bin_dir.mkdir()
        ledger = bin_dir / "ledger"
        ledger.write_text('#!/bin/sh\ncase "$LEDGER_DIR" in */open) echo \'{"tasks": [{"id": "a"}]}\' ;;'
                          ' */asked) echo \'{"tasks": [], "inbox": {"driver": 1}}\' ;;'
                          ' *) echo \'{"tasks": [], "inbox": {}}\' ;; esac\n')
        ledger.chmod(0o755)
        env = dict(self.env, COS_STATE=str(state), PATH=f"{bin_dir}:{os.environ['PATH']}")
        env.pop("LEDGER_DIR")
        got = self.run_lock("--ensure", "--all", env=env)
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertEqual(got.stdout.count("started, pid"), 2, got.stdout)
        for name in ("open", "asked"):
            self.assertIn(str((state / name).resolve()), got.stdout)
            opened = dict(self.env, LEDGER_DIR=str(state / name))
            self.addCleanup(self.kill_owner_of, opened)
            self.assertTrue(json.loads(self.run_lock("--owner", env=opened).stdout)["running"])
        self.assertFalse((state / "closed" / "heartbeat.lock").exists())

    def kill_owner_of(self, env):
        saved, self.env = self.env, env
        try:
            self.kill_owner()
        finally:
            self.env = saved


if __name__ == "__main__":
    unittest.main()
