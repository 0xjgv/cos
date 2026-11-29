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
from unittest import mock

from cos import chief
from cos.bin import tell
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

    def test_managed_chief_starts_in_herdr_and_attaches_in_the_current_pane(self):
        viewer_env = dict(self.env, HC_SOCKET=str(self.root / "hc.sock"))
        config = str(self.root / "claude account")
        with mock.patch.dict(os.environ, dict(self.env, CLAUDE_CONFIG_DIR=config, CLAUDE_CODE_SESSION_ID="old"),
                             clear=True), \
                mock.patch.object(chief.herdr, "hc_env", return_value=viewer_env), \
                mock.patch.object(chief.herdr, "core_id", return_value="a" * 32), \
                mock.patch.object(chief.herdr, "rpc", return_value={"state": "live", "address": "t3"}) as rpc, \
                mock.patch.object(chief, "label_view") as label, \
                mock.patch.object(chief.shutil, "which", return_value="/stub/hc"), \
                mock.patch.object(chief.subprocess, "call", return_value=0) as attach:
            self.assertEqual(chief.launch(["--hc", "--resume", "native-id"]), 0)
        args, params = rpc.call_args
        self.assertEqual(args, ("terminal.run",))
        self.assertEqual(params["env"]["COS_ROLE"], "chief")
        self.assertEqual(params["env"]["LEDGER_AS"], "driver")
        self.assertEqual(params["env"]["COS_HC_MACHINE"], "a" * 32)
        self.assertEqual(params["env"]["COS_HC_NAME"], params["name"])
        self.assertEqual(params["env"]["COS_HC_LAUNCH"], params["labels"]["cos.launch"])
        self.assertEqual(params["env"]["CLAUDE_CONFIG_DIR"], config)
        self.assertNotIn("CLAUDE_CODE_SESSION_ID", params["env"])
        command = params["argv"]
        self.assertEqual(command[command.index("--resume") + 1], "native-id")
        settings = json.loads(command[command.index("--settings") + 1])
        self.assertEqual(settings["hooks"]["SessionStart"][0]["hooks"][0]["command"], "cos claim-hook")
        label.assert_called_once_with("block:first", params["name"])
        attach.assert_called_once_with(["/stub/hc", "attach", "t3"], env=viewer_env)

    def test_managed_chief_requires_a_viewer_before_spawn(self):
        with mock.patch.dict(os.environ, self.env, clear=True), mock.patch.object(chief.shutil, "which", return_value=None), \
                mock.patch.object(chief.herdr, "rpc") as rpc, mock.patch("sys.stderr"):
            self.assertEqual(chief.launch(["--hc"]), 1)
        rpc.assert_not_called()

    def test_managed_chief_prints_address_on_viewer_failure(self):
        with mock.patch.dict(os.environ, self.env, clear=True), \
                mock.patch.object(chief.herdr, "hc_env", return_value=self.env), \
                mock.patch.object(chief.herdr, "core_id", return_value="a" * 32), \
                mock.patch.object(chief.herdr, "rpc", return_value={"state": "live", "address": "t3"}), \
                mock.patch.object(chief, "label_view"), mock.patch.object(chief.shutil, "which", return_value="/stub/hc"), \
                mock.patch.object(chief.subprocess, "call", return_value=42), mock.patch("sys.stderr") as err:
            self.assertEqual(chief.launch(["--hc"]), 42)
        self.assertIn("hc attach t3", "".join(c.args[0] for c in err.write.call_args_list))

    def test_managed_chief_reuses_a_custom_pane_label(self):
        result = subprocess.CompletedProcess([], 0, stdout='{"block":{"label":"My existing pane"}}')
        with mock.patch.object(chief.subprocess, "run", return_value=result) as rex:
            chief.label_view("block:first", "cos-name")
        self.assertEqual(len(rex.call_args_list), 1)
        self.assertEqual(rex.call_args.args[0][-3:], ["inspect", "block:first", "--json"])


class CommunicationTests(unittest.TestCase):
    parent = {"hc_name": "chief", "hc_terminal": "t3", "hc_machine": "a" * 32, "hc_launch": "f" * 32}
    child = {"hc_name": "lead", "hc_terminal": "t7", "hc_machine": "a" * 32, "hc_launch": "b" * 32}

    def setUp(self):
        self.task = {"id": "lead", "lead": "lead", "fields": {
            "runner": "hc", "lead_machine": self.child["hc_machine"], "lead_terminal": self.child["hc_terminal"],
            "lead_launch": self.child["hc_launch"], "lead_conversation": "codex:child", "owner": "claude-code:parent",
            **{f"parent_{key}": value for key, value in self.parent.items()}}}

    def test_send_routes_to_a_live_lead_or_its_recorded_parent(self):
        packet = "DONE: one line\nAnother line."
        reply = {"result": "delivered", "why": "sent"}
        for target, route, conv in (("--parent", self.parent, "claude-code:parent"),
                                    ("lead", self.child, "codex:child")):
            with self.subTest(target=target), mock.patch.dict(os.environ, LEDGER_AS="lead"), \
                    mock.patch.object(tell, "read_task", return_value=self.task) as ledger, \
                    mock.patch.object(tell.herdr, "deliver_hc", return_value=reply) as send, \
                    mock.patch("sys.stdout"):
                self.assertEqual(tell.main([target, packet]), 0)
                ledger.assert_called_once_with("lead")
                request = send.call_args.args[0]
                self.assertTrue(request.pop("id"))
                self.assertEqual(request, dict(route, packet=packet, conv=conv))

    def test_incomplete_route_does_not_send(self):
        del self.task["fields"]["lead_terminal"]
        with mock.patch.object(tell, "read_task", return_value=self.task), \
                mock.patch.object(tell.herdr, "deliver_hc") as send, mock.patch("sys.stderr"):
            self.assertEqual(tell.main(["lead", "message"]), 1)
            send.assert_not_called()

    def test_launcher_recovers_parent_conversation_from_bound_terminal(self):
        row = {"state": "live", "name": "chief", "labels": {"cos.launch": self.parent["hc_launch"],
                                                             "cos.conv": "claude-code:parent"}}
        with mock.patch.object(tell.claim, "hc_where", return_value=self.parent), \
                mock.patch.object(tell.herdr, "core_id", return_value=self.parent["hc_machine"]), \
                mock.patch.object(tell.herdr, "rpc", return_value=row):
            self.assertEqual(tell.parent_route(""), dict(self.parent, conv="claude-code:parent"))
            with self.assertRaisesRegex(ValueError, "no verified Herdr terminal"):
                tell.parent_route("claude-code:other")
