"""wakes.db as the hooks, the CLI and cos serve's loop share it, each in a process of its own: writers at once lose no
row, and `cos wakes` on a file it cannot use exits 1 naming the file and the cause."""
import contextlib
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BIN = ROOT / "cos" / "bin"
URL = "https://github.com/o/r/pull/1"
# One pass whose every GitHub read fails, with an outside no step may reach.
TICK = """import sys, wakes
class Outside:
    def __getattr__(self, name):
        raise AssertionError(f"the pass reached {name}")
sys.exit(0 if wakes.tick(github=lambda keys: (dict.fromkeys(keys), dict.fromkeys(keys, "gh timed out")),
                         fx=Outside()) else 3)
"""


class Store(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="cos wakes store ")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.state, self.db = self.root / "state", self.root / "state" / "wakes.db"
        reason = self.root / "reason-network"
        reason.write_text("#!/bin/sh\necho '{\"sessions\": [{\"is_me\": true, \"address\": \"me/s1\"}]}'\n")
        reason.chmod(0o755)
        self.env = {k: v for k, v in os.environ.items()
                    if k not in ("LEDGER_DIR", "LEDGER_AS", "COS_ROLE", "REX_BLOCK", "CLAUDECODE",
                                 "CLAUDE_CODE_SESSION_ID")}
        self.env.update(COS_STATE=str(self.state), PYTHONPATH=f"{BIN}{os.pathsep}{ROOT}", REASON_NETWORK=str(reason),
                        HOME=str(self.root))

    def seed(self, *rows):
        """rows (kind, key, doc) written to wakes.db as wakes.py writes them."""
        code = ("import json, sys, wakes\nwith wakes.write() as tx:\n"
                "    for row in json.loads(sys.argv[1]):\n        tx.put(*row)")
        subprocess.run([sys.executable, "-c", code, json.dumps(rows)], env=self.env, check=True)

    def docs(self):
        with contextlib.closing(sqlite3.connect(self.db)) as db:
            return {(kind, key): json.loads(doc) for kind, key, doc in db.execute("SELECT kind, key, doc FROM docs")}

    @contextlib.contextmanager
    def locked(self):
        """wakes.db's write lock, held by another process's transaction as a writer holds it."""
        with contextlib.closing(sqlite3.connect(self.db, isolation_level=None)) as db:
            db.execute("BEGIN IMMEDIATE")
            yield
            db.execute("COMMIT")

    def spawn(self, argv, stdin="", **env):
        p = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                             env=dict(self.env, **env), cwd=self.root)
        p.stdin.write(stdin)
        p.stdin.close()
        self.addCleanup(lambda: p.poll() is None and (p.kill(), p.communicate()))
        return p

    def test_hooks_the_cli_and_a_pass_writing_at_once_lose_no_row(self):
        convs = [f"claude-code:s-{i}" for i in range(6)]
        self.seed(["PR", URL, {"subscribers": [{"conv": c, "status": "offline", "via": "push"} for c in convs],
                               "due": 0}])
        watched = {f"https://github.com/o/r/pull/{n}": f"claude-code:w-{n}" for n in range(2, 6)}
        # Every writer queues on this lock, then all race for the file the moment it goes.
        with self.locked():
            procs = [self.spawn([sys.executable, "-m", "cos.cli", "claim-hook"], json.dumps(
                {"hook_event_name": "SessionStart", "source": "resume", "session_id": f"s-{i}",
                 "cwd": str(self.root / f"w{i}")})) for i in range(len(convs))]
            procs += [self.spawn([sys.executable, "-m", "cos.cli", "watch", url], CLAUDE_CODE_SESSION_ID=conv[12:])
                      for url, conv in watched.items()]
            procs.append(self.spawn([sys.executable, "-c", TICK]))
            time.sleep(1)
        got = [(p.returncode, err) for p in procs for _, err in [p.communicate(timeout=60)]]
        self.assertTrue(all(code == 0 for code, _ in got), got)
        self.assertFalse((self.state / ".sessions/hook.log").exists(), "a hook logged a failed write")
        self.assertTrue(all(line.startswith("cos wakes: GitHub answered none of ") for line in got[-1][1].splitlines()),
                        got[-1][1])
        docs = self.docs()
        self.assertEqual({s["conv"]: (s["status"], s["cwd"]) for s in docs[("PR", URL)]["subscribers"]},
                         {c: ("active", str(self.root / f"w{i}")) for i, c in enumerate(convs)}, "each resume")
        self.assertGreater(docs[("PR", URL)]["due"], 0, "the pass's failed read moved the PR's next read on")
        for url, conv in watched.items():
            self.assertEqual([s["conv"] for s in docs[("PR", url)]["subscribers"]], [conv], url)

    def test_two_hooks_of_one_session_at_once_print_its_missed_wake_once_and_refuse_its_stop_once(self):
        # As a Claude chief runs each hook twice: its own settings carry cos's hooks beside its --settings.
        wake = {"key": "aaaaaaa1/ci-failed", "packet": "WAKE ci-failed · PR #1"}
        self.seed(["PR", URL, {"subscribers": [{"conv": "claude-code:s-1", "status": "offline", "via": "push"}],
                               "missed": wake, "wake": wake,
                               "last": {"state": "OPEN", "flags": ["ci-failed"], "wake_key": wake["key"]}}])
        (self.state / "machine.json").write_text('{"reason": "m", "person": "m-person", "stop_gate": "block"}')

        def twice(event, **more):
            body = json.dumps({"hook_event_name": event, "session_id": "s-1", "cwd": str(self.root), **more})
            return [self.spawn([sys.executable, "-m", "cos.cli", "claim-hook"], body) for _ in range(2)]
        with self.locked():  # both resumes queue on the write lock, then race for it
            procs = twice("SessionStart", source="resume")
            time.sleep(1)
        first, second = sorted(p.communicate(timeout=60)[0] for p in procs)
        self.assertEqual(first, "")
        self.assertTrue(second.startswith(f"cos: a WAKE for {URL} came while this session was closed:\nWAKE ci-failed"),
                        second)
        first, second = sorted(p.communicate(timeout=60)[0] for p in twice("Stop", stop_hook_active=False))
        self.assertEqual((first, json.loads(second)["decision"]), ("", "block"))
        rows = (self.state / ".sessions" / "stops.jsonl").read_text().splitlines()
        self.assertEqual([json.loads(r)["key"] for r in rows], [wake["key"]])
        self.assertFalse((self.state / ".sessions/hook.log").exists(), "a hook logged a failure")

    def test_writers_that_make_the_file_at_once_lose_no_row(self):
        go = self.root / "go"
        code = ("import os, sys, time, wakes\nwhile not os.path.exists(sys.argv[1]):\n    time.sleep(0.001)\n"
                "with wakes.write() as tx:\n    tx.put('PR', sys.argv[2], {'due': 0})")
        urls = [f"https://github.com/o/r/pull/{n}" for n in range(1, 25)]
        procs = [self.spawn([sys.executable, "-c", code, str(go), url]) for url in urls]
        time.sleep(1)  # each waits on go
        go.touch()
        got = [(p.returncode, err) for p in procs for _, err in [p.communicate(timeout=60)]]
        self.assertEqual(got, [(0, "")] * len(urls))
        self.assertEqual(sorted(key for _, key in self.docs()), sorted(urls))

    def test_a_session_whose_ledger_is_outside_the_state_root_shares_the_machines_wakes_db_and_lock(self):
        # LEDGER_DIR at a ledger elsewhere (README's ledger override): its cos watch and a pass run beside it both use
        # <COS_STATE>/wakes.db and wakes.lock, which a pass without LEDGER_DIR reads.
        ledger = {"LEDGER_DIR": str(self.root / "elsewhere" / "cos-x")}
        done = subprocess.run([sys.executable, "-m", "cos.cli", "watch", URL], capture_output=True, text=True,
                              timeout=60, env=dict(self.env, CLAUDE_CODE_SESSION_ID="w-1", **ledger))
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        done = subprocess.run([sys.executable, "-c", TICK], capture_output=True, text=True, timeout=60,
                              env=dict(self.env, **ledger))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual([s["conv"] for s in self.docs()[("PR", URL)]["subscribers"]], ["claude-code:w-1"])
        self.assertGreater(self.docs()[("PR", URL)]["due"], 0, "the pass's failed read moved the PR's next read on")
        self.assertTrue((self.state / "wakes.lock").exists())
        self.assertFalse((self.root / "elsewhere").exists())

    def test_cos_wakes_on_a_file_it_cannot_use_exits_1_naming_the_file_and_the_cause(self):
        # A PR due a read whose gh fails: the pass writes its next read, after a line naming gh's failure.
        self.seed(["PR", URL, {"due": 0}])
        (self.root / "bin").mkdir()
        (self.root / "bin/gh").write_text("#!/bin/sh\necho 'gh: offline' >&2\nexit 1\n")
        (self.root / "bin/gh").chmod(0o755)
        env = dict(self.env, PATH=f"{self.root / 'bin'}{os.pathsep}{self.env['PATH']}")
        with self.locked():
            done = subprocess.run([sys.executable, "-m", "cos.cli", "wakes"], env=env, capture_output=True,
                                  text=True, timeout=60)
        self.assertEqual((done.returncode, done.stderr.splitlines()[-1:]), (1, [f"cos wakes: {self.db}: database is locked"]))
        for name in ("wakes.db", "wakes.db-wal", "wakes.db-shm"):
            (self.state / name).unlink(missing_ok=True)
        self.db.mkdir()
        done = subprocess.run([sys.executable, "-m", "cos.cli", "wakes"], env=self.env, capture_output=True, text=True,
                              timeout=60)
        self.assertEqual((done.returncode, done.stderr), (1, f"cos wakes: {self.db}: unable to open database file\n"))


if __name__ == "__main__":
    unittest.main()
