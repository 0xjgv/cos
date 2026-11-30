import http.server
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
for _key in ("LEDGER_DIR", "LEDGER_AS"):
    os.environ.pop(_key, None)


ROOT = Path(__file__).resolve().parents[1]
CLI = [sys.executable, "-m", "cos.cli"]


class ChiefTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="cos chief ")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.env = dict(os.environ, PATH=f"{self.bin}:{os.environ['PATH']}",
                        PYTHONPATH=str(ROOT), LEDGER_DIR=str(self.root / "ledger"),
                        REX_SESSION="session:chief-tests", REX_BLOCK="block:first",
                        COS_RESTATE_INGRESS="http://127.0.0.1:9")
        self.env.pop("LEDGER_AS", None)
        self.script("claude", f"""#!{sys.executable}
import os
import json
from pathlib import Path
import sys
if "--report" in sys.argv:
    print(json.dumps([sys.argv[1:], os.environ["LEDGER_DIR"], os.environ["LEDGER_AS"],
                      os.environ["COS_ROLE"], os.environ.get("COS_PROFILE")]))
if "--hold" not in sys.argv:
    raise SystemExit(0)
(Path(os.environ["LEDGER_DIR"]) / "ready").touch()
print("ready", flush=True)
sys.stdin.readline()
""")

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

    def chief_ready(self):
        return (self.root / "ledger" / "ready").is_file()

    def test_chief_sends_nothing_to_restate(self):
        got = []

        class Ingress(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers.get("content-length") or 0))
                got.append((self.path, self.headers.get("idempotency-key"), json.loads(body)))
                self.send_response(202)
                self.end_headers()
                self.wfile.write(b'{"status": "Accepted"}')

            def log_message(self, *args):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Ingress)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        result = self.cli("chief", "--report", env=dict(self.env, COS_RESTATE_INGRESS=f"http://127.0.0.1:{server.server_port}"))
        self.assertEqual((result.returncode, result.stderr, got), (0, "", []))

    def test_default_name_ledger_and_claude_args(self):
        repo = self.root / ".my repo"
        subprocess.run(["git", "init", "-q", repo], check=True)
        (repo / "child").mkdir()
        env = dict(self.env, XDG_STATE_HOME=str(self.root / "state"))
        del env["LEDGER_DIR"]
        env["COS_PROFILE"] = "inherited"
        result = subprocess.run([*CLI, "chief", "--report", "--resume", "a b"],
                                env=env, cwd=repo / "child", capture_output=True, text=True, timeout=8)
        self.assertEqual(result.returncode, 0, result.stderr)
        args, ledger, actor, role, profile = json.loads(result.stdout.splitlines()[-1])
        self.assertEqual(args[:7], ["--model", "opus", "--name", "cos-myrepo", "--report", "--resume", "a b"])
        self.assertIn("# Chief of staff", args[args.index("--append-system-prompt") + 1])
        self.assertEqual(Path(ledger), self.root.resolve() / "state/cos/cos-myrepo")
        self.assertEqual(actor, "driver")
        self.assertEqual((role, profile), ("chief", None))
        mark = self.root / "state/cos/.sessions/chiefs/claude-code:a%20b"
        self.assertEqual(mark.read_text(), ledger, "a resumed chief is registered on its ledger")

    def test_a_new_chief_runs_a_session_id_it_registers(self):
        result = self.cli("chief", "--report")
        self.assertEqual(result.returncode, 0, result.stderr)
        args = json.loads(result.stdout.splitlines()[-1])[0]
        native = args[args.index("--session-id") + 1]
        mark = self.root / ".sessions" / "chiefs" / f"claude-code:{native}"
        self.assertEqual(mark.read_text(), str((self.root / "ledger").resolve()))
        result = self.cli("chief", "--report", "--continue")
        self.assertNotIn("--session-id", json.loads(result.stdout.splitlines()[-1])[0])

    def test_a_second_session_on_the_ledger_is_not_refused(self):
        first = self.start("chief", "--hold")
        self.wait_for(lambda: self.chief_ready() or first.poll() is not None)
        self.assertIsNone(first.poll(), first.stderr.read() if first.poll() is not None else "")
        second = self.cli("chief", "--report", env=dict(self.env, REX_BLOCK="block:second"))
        self.assertEqual(second.returncode, 0, second.stderr)
        args = json.loads(second.stdout.splitlines()[-1])[0]
        self.assertNotIn("hooks", json.loads(args[args.index("--settings") + 1]))
        self.assertEqual(first.communicate("\n", timeout=5)[0], "ready\n")
        self.assertEqual(sorted(p.name for p in (self.root / "ledger").iterdir()), ["ready"])
