import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import unittest
# A chief's shell exports these; no test may inherit them (make test leaks them on purpose).
for _key in ("COS_CHIEF_TOKEN", "LEDGER_DIR", "LEDGER_AS"):
    os.environ.pop(_key, None)


ROOT = Path(__file__).resolve().parents[1]
CLI = [sys.executable, "-m", "cos.cli"]


class ChiefTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="cos chief ")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.addCleanup(self.kill_heartbeats)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.env = dict(os.environ, PATH=f"{self.bin}:{os.environ['PATH']}",
                        PYTHONPATH=str(ROOT), LEDGER_DIR=str(self.root / "ledger"),
                        REX_SESSION="session:chief-tests", REX_BLOCK="block:first",
                        COS_HEARTBEAT_INTERVAL="300")
        for key in ("LEDGER_AS",):
            self.env.pop(key, None)
        self.script("ledger", """#!/bin/sh
ps -o pgid= -p "$$" >"$LEDGER_DIR/beat-pgid"
mv "$LEDGER_DIR/beat-pgid" "$LEDGER_DIR/beat-entered"
printf '{}\\n'
""")
        self.script("claude", f"""#!{sys.executable}
import os
import json
from pathlib import Path
import subprocess
import sys
if "--report" in sys.argv:
    print(json.dumps([sys.argv[1:], os.environ["LEDGER_DIR"], os.environ["LEDGER_AS"]]))
if "--hold" not in sys.argv:
    raise SystemExit(0)
(Path(os.environ["LEDGER_DIR"]) / "ready").touch()
print("ready", flush=True)
sys.stdin.readline()
""")

    def kill_heartbeats(self):
        """Every heartbeat a chief left running under the temp dir: they outlive their chiefs."""
        for lock in self.root.rglob("heartbeat.lock"):
            try:
                owner = json.loads(lock.read_text())
            except ValueError:
                continue
            for pid, kill in ((owner.get("worker"), os.killpg), (owner.get("pid"), os.kill)):
                try:
                    kill(pid, signal.SIGKILL)
                except (ProcessLookupError, PermissionError, TypeError):
                    pass

    def script(self, name, source):
        path = self.bin / name
        path.write_text(source)
        path.chmod(0o755)

    def stop(self, proc):
        if proc.poll() is None:
            proc.kill()
        proc.communicate(timeout=5)

    def wait_for(self, check):
        deadline = time.monotonic() + 6
        while time.monotonic() < deadline:
            if check():
                return
            time.sleep(0.03)
        self.fail("timed out waiting for process state")

    def cli(self, *args, env=None):
        return subprocess.run([*CLI, *args], env=self.env if env is None else env,
                              cwd=self.root, capture_output=True, text=True, timeout=8)

    def start(self, *args, env=None):
        proc = subprocess.Popen([*CLI, *args], env=self.env if env is None else env,
                                cwd=self.root, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True)
        self.addCleanup(self.stop, proc)
        return proc

    def heartbeat_owner(self, env=None):
        result = self.cli("heartbeat", "--owner", env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def heartbeat_started(self, env=None):
        ready = Path((env or self.env)["LEDGER_DIR"]) / "beat-entered"
        self.wait_for(ready.is_file)
        owner = self.heartbeat_owner(env)
        self.assertTrue(owner["running"])
        self.addCleanup(self.stop_heartbeat_group, int(ready.read_text()), owner["pid"], env)
        ready.unlink()

    def stop_heartbeat_group(self, group, supervisor, env):
        owner = self.heartbeat_owner(env)
        if not owner["running"] or owner.get("pid") != supervisor:
            return
        try:
            os.killpg(group, signal.SIGKILL)
        except ProcessLookupError:
            pass

    def chief_ready(self):
        return (self.root / "ledger" / "ready").is_file()

    def test_default_name_ledger_and_claude_args(self):
        repo = self.root / ".my repo"
        subprocess.run(["git", "init", "-q", repo], check=True)
        (repo / "child").mkdir()
        env = dict(self.env, XDG_STATE_HOME=str(self.root / "state"))
        del env["LEDGER_DIR"]
        result = subprocess.run([*CLI, "chief", "--report", "--resume", "a b"],
                                env=env, cwd=repo / "child", capture_output=True, text=True, timeout=8)
        self.assertEqual(result.returncode, 0, result.stderr)
        args, ledger, actor = json.loads(result.stdout.splitlines()[-1])
        self.assertEqual(args[:7], ["--model", "opus", "--name", "cos-myrepo", "--report", "--resume", "a b"])
        self.assertIn("# Chief of staff", args[args.index("--append-system-prompt") + 1])
        self.assertEqual(Path(ledger), self.root.resolve() / "state/cos/cos-myrepo")
        self.assertEqual(actor, "driver")

    def test_same_ledger_refuses_second_chief_through_a_symlink(self):
        first = self.start("chief", "--hold")
        self.wait_for(lambda: self.chief_ready() or first.poll() is not None)
        self.assertIsNone(first.poll(), first.stderr.read() if first.poll() is not None else "")
        alias = self.root / "alias"
        alias.symlink_to(self.root / "ledger")
        result = self.cli("chief", env=dict(self.env, LEDGER_DIR=str(alias), REX_BLOCK="block:second"))
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("block:first", result.stderr)
        self.assertIn("session:chief-tests", result.stderr)
        stdout, _ = first.communicate("\n", timeout=5)
        self.assertTrue(stdout.endswith("started, pid %d\nready\n" % self.heartbeat_owner()["pid"]), stdout)
        restart = self.cli("chief")
        self.assertEqual(restart.returncode, 0, restart.stderr)

    def test_chief_ensures_a_heartbeat_that_outlives_it(self):
        other_env = dict(self.env, LEDGER_DIR=str(self.root / "other"), REX_BLOCK="block:second")
        other = self.start("chief", "--hold", env=other_env)
        self.heartbeat_started(other_env)
        other_beat = self.heartbeat_owner(other_env)["pid"]
        for crash in (False, True):
            with self.subTest(crash=crash):
                first = self.start("chief", "--hold")
                self.wait_for(lambda: self.chief_ready() or first.poll() is not None)
                if not crash:
                    self.heartbeat_started()
                beat = self.heartbeat_owner()["pid"]
                if crash:
                    first.kill()
                    first.communicate(timeout=5)
                else:
                    first.communicate("\n", timeout=5)
                    self.assertEqual(first.returncode, 0)
                (self.root / "ledger" / "ready").unlink()
                # The chief is gone; its heartbeat is not.
                self.assertEqual(self.heartbeat_owner()["pid"], beat)
                self.assertEqual(self.heartbeat_owner(other_env)["pid"], other_beat)
                self.assertIsNone(other.poll())
                # A new chief finds it healthy and starts no second one.
                restarted = self.cli("chief")
                self.assertEqual(restarted.returncode, 0, restarted.stderr)
                self.assertIn(f"running, pid {beat}", restarted.stdout)
        other.communicate("\n", timeout=5)
        self.assertEqual(self.heartbeat_owner(other_env)["pid"], other_beat)

    def test_existing_heartbeat_is_kept(self):
        legacy = self.start("heartbeat")
        self.heartbeat_started()
        result = self.cli("chief")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"running, pid {self.heartbeat_owner()['pid']}", result.stdout)
        self.assertIsNone(legacy.poll())
        legacy.terminate()
        legacy.communicate(timeout=5)
        self.wait_for(lambda: not self.heartbeat_owner()["running"])


class ChiefAddressTests(unittest.TestCase):
    """The chief's SessionStart hook records its session; cos chief-address resolves it live."""

    script, cli, start, stop = ChiefTests.script, ChiefTests.cli, ChiefTests.start, ChiefTests.stop
    kill_heartbeats = ChiefTests.kill_heartbeats

    def setUp(self):
        ChiefTests.setUp(self)
        # Reason's who: the sessions in reason.json, `is_me` for the one whose
        # session id is CLAUDE_CODE_SESSION_ID; offline sessions never resolve.
        # It finds the file by its own path: the lookup runs it with a bare environment.
        self.script("reason-network", f"""#!{sys.executable}
import json, os, sys
assert sys.argv[1:] == ["who", "--json"], sys.argv
me = os.environ.get("CLAUDE_CODE_SESSION_ID")
root = os.path.join(os.path.dirname(sys.argv[0]), "..")
rows = json.load(open(os.path.join(root, "reason.json")))
# during-who.json: a record the chief's hook writes while this call runs.
if os.path.exists(os.path.join(root, "during-who.json")):
    os.replace(os.path.join(root, "during-who.json"), os.path.join(root, "ledger", "chief-address.json"))
print(json.dumps({{"sessions": [dict(r, is_me=r.pop("sid") == me and r["status"] != "offline") for r in rows]}}))
""")
        # Claude: runs the SessionStart hook from its --settings for $STUB_SID, again for
        # each `hook <sid>` line (resume, compaction, /clear), and exits on an empty line.
        self.script("claude", f"""#!{sys.executable}
import json, os, subprocess, sys

settings = json.loads(sys.argv[sys.argv.index("--settings") + 1])
hook = settings["hooks"]["SessionStart"][0]["hooks"][0]["command"]
fire = lambda sid: subprocess.run(hook, shell=True, check=True, text=True, input=json.dumps({{"session_id": sid}}))
if os.environ.get("STUB_SID"):
    fire(os.environ["STUB_SID"])
print("ready", flush=True)
for line in sys.stdin:
    if not line.strip():
        break
    fire(line.split()[1])
    print("fired", flush=True)
""")
        self.reason = self.root / "reason.json"
        self.env["REASON_NETWORK"] = str(self.bin / "reason-network")
        self.env.pop("CLAUDE_CODE_SESSION_ID", None)
        self.record = self.root / "ledger" / "chief-address.json"
        self.chief = None

    def chief_start(self, session=None):
        """End the running chief, then launch a new one whose hook records session."""
        self.chief_end()
        self.chief = self.start("chief", env=dict(self.env, STUB_SID=session or ""))
        # cos chief prints its heartbeat ensure first.
        if not self.chief.stdout.readline().startswith("heartbeat ") or self.chief.stdout.readline() != "ready\n":
            self.fail(self.chief.communicate(timeout=5)[1])

    def chief_end(self):
        if self.chief:
            self.chief.communicate("\n", timeout=5)
            self.chief = None

    def hook(self, session):
        """The running chief's hook fires again: a resume, compaction or /clear."""
        self.chief.stdin.write(f"hook {session}\n")
        self.chief.stdin.flush()
        self.assertEqual(self.chief.stdout.readline(), "fired\n")

    def sessions(self, *rows):
        self.reason.write_text(json.dumps([dict(zip(("sid", "address", "status"), r)) for r in rows]))

    def lookup(self):
        return self.cli("chief-address")

    def test_chief_start_records_its_session_and_lease(self):
        self.chief_start("sid-1")
        rec = json.loads(self.record.read_text())
        self.assertEqual(rec["session_id"], "sid-1")
        self.assertEqual(rec["token"], json.loads((self.root / "ledger" / "chief.lock").read_text())["token"])

    def test_lookup_returns_the_newest_live_chief(self):
        self.chief_start("sid-1")
        self.sessions(("sid-1", "me/cos-x", "busy"))
        self.assertEqual(self.lookup().stdout, "me/cos-x\n")
        # The chief restarts: Reason keeps cos-x a day, so the new one is cos-x-2.
        self.chief_start("sid-2")
        self.sessions(("sid-1", "me/cos-x", "offline"), ("sid-2", "me/cos-x-2", "idle"))
        result = self.lookup()
        self.assertEqual((result.returncode, result.stdout), (0, "me/cos-x-2\n"), result.stderr)
        self.assertEqual(json.loads(self.record.read_text())["address"], "me/cos-x-2")

    def test_offline_chief_is_reported_not_used(self):
        self.chief_start("sid-1")
        self.sessions(("sid-1", "me/cos-x", "busy"))
        self.assertEqual(self.lookup().returncode, 0)
        self.hook("sid-1")  # a resume or compaction keeps the session
        self.sessions(("sid-1", "me/cos-x", "offline"), ("sid-9", "me/cos-x-2", "busy"))
        result = self.lookup()
        self.assertEqual((result.returncode, result.stdout), (1, ""))
        self.assertIn("the chief me/cos-x is offline", result.stderr)

    def test_ended_chief_never_wins(self):
        self.chief_start("sid-1")
        self.sessions(("sid-1", "me/cos-x", "busy"))
        self.assertEqual(self.lookup().stdout, "me/cos-x\n")
        # The chief ends, but Reason still lists its session live.
        self.chief_end()
        result = self.lookup()
        self.assertEqual((result.returncode, result.stdout), (1, ""))
        self.assertIn("me/cos-x of an ended chief", result.stderr)
        self.assertIn("no chief holds the lease", result.stderr)
        # A new chief holds the lease before its hook records anything.
        self.chief_start()
        result = self.lookup()
        self.assertEqual((result.returncode, result.stdout), (1, ""))
        self.assertIn("the live chief has not recorded its address yet", result.stderr)
        # Its record does not inherit the ended chief's address to fall back to.
        self.hook("sid-2")
        self.assertIsNone(json.loads(self.record.read_text())["address"])
        self.assertIn("session sid-2 is offline", self.lookup().stderr)

    def test_lookup_refresh_keeps_a_record_written_meanwhile(self):
        self.chief_start("sid-1")
        self.sessions(("sid-1", "me/cos-x", "busy"))
        # The chief runs /clear while a lead's lookup waits on Reason.
        newer = dict(json.loads(self.record.read_text()), session_id="sid-2", address=None)
        (self.root / "during-who.json").write_text(json.dumps(newer))
        self.assertEqual(self.lookup().stdout, "me/cos-x\n")
        self.assertEqual(json.loads(self.record.read_text()), newer)

    def test_record_by_address_is_checked_by_address(self):
        # cos start in a chief not launched by cos chief: no lease, no token, no session id.
        subprocess.run([sys.executable, str(ROOT / "cos/bin/chiefaddr.py"), "record", "me/cos-x"],
                       env=self.env, check=True, stdin=subprocess.DEVNULL)
        self.sessions(("sid-1", "me/cos-x", "busy"))
        self.assertEqual(self.lookup().stdout, "me/cos-x\n")
        self.sessions(("sid-1", "me/cos-x", "offline"))
        self.assertIn("offline", self.lookup().stderr)

    def test_stale_session_falls_back_to_the_recorded_address(self):
        subprocess.run([sys.executable, str(ROOT / "cos/bin/chiefaddr.py"), "record", "me/cos-x-2"],
                       env=dict(self.env, CLAUDE_CODE_SESSION_ID="sid-old"), check=True, stdin=subprocess.DEVNULL)
        self.sessions(("sid-new", "me/cos-x-2", "busy"))
        self.assertEqual(self.lookup().stdout, "me/cos-x-2\n")

    def test_new_session_keeps_the_address_to_fall_back_to(self):
        self.chief_start("sid-1")
        self.sessions(("sid-1", "me/cos-x", "busy"))
        self.assertEqual(self.lookup().stdout, "me/cos-x\n")
        self.hook("sid-2")  # /clear: a new session id Reason may not resolve yet
        self.assertEqual(self.lookup().stdout, "me/cos-x\n")

    def test_no_record_is_reported(self):
        result = self.lookup()
        self.assertEqual(result.returncode, 1)
        self.assertIn("no chief recorded", result.stderr)
