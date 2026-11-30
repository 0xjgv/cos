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

    def stub_liveness(self, live_convs=(), live_panes=(), reason_fails=False):
        """Reason's `who` says each conversation in live_convs is online; Rex runs claude in each of live_panes."""
        (self.root / "live.json").write_text(json.dumps({"convs": list(live_convs), "panes": list(live_panes)}))
        self.script("reason", f"""#!{sys.executable}
import json, os, sys
live = json.load(open({str(self.root / "live.json")!r}))
if {reason_fails!r} or sys.argv[1:] != ["who", "--json"]:
    raise SystemExit(1)
me = os.environ.get("CLAUDE_CODE_SESSION_ID")
print(json.dumps({{"sessions": [{{"is_me": True, "status": "online", "address": "me/" + me + "@mini", "since": 1}}]
                  if me in live["convs"] else []}}))
""")
        self.script("rex", f"""#!{sys.executable}
import json, sys
live = json.load(open({str(self.root / "live.json")!r}))
args = sys.argv[sys.argv.index("8s") + 1:]
if args[:2] == ["session", "inspect"]:
    if args[2] not in live["panes"]:
        print('block target "' + args[2] + '" not found', file=sys.stderr)
        raise SystemExit(1)
    print(json.dumps({{"session_id": "session:chief"}}))
elif args[-1] == "process":
    print(json.dumps({{"foreground": {{"name": "claude"}}}}))
elif args[-1] == "program_status":
    print(json.dumps({{"records": []}}))
else:
    raise SystemExit(1)
""")
        self.env["REASON_NETWORK"] = str(self.bin / "reason")

    def record(self, conv="claude-code:old-chief", pane="block:old"):
        (self.root / "ledger").mkdir(exist_ok=True)
        (self.root / "ledger" / "chief.json").write_text(json.dumps(
            {"conv": conv, "pane": pane, "session": "session:chief", "cwd": str(self.root)}))

    def recorded(self):
        return json.loads((self.root / "ledger" / "chief.json").read_text())

    def launched(self, result):
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout.splitlines()[-1])[0]

    def test_a_new_chief_gets_a_session_id_and_is_recorded(self):
        self.stub_liveness()
        args = self.launched(self.cli("chief", "--report"))
        self.assertNotIn("hooks", json.loads(args[args.index("--settings") + 1]))
        conv = args[args.index("--session-id") + 1]
        rec = self.recorded()
        self.assertLess(time.time() - rec.pop("started"), 30)
        self.assertEqual(rec, {"conv": f"claude-code:{conv}", "pane": "block:first",
                               "session": "session:chief-tests", "cwd": os.path.realpath(self.root)})

    def test_a_chief_just_started_outside_rex_counts_as_live(self):
        self.stub_liveness()
        env = {k: v for k, v in self.env.items() if k not in ("REX_BLOCK", "REX_SESSION")}
        self.launched(self.cli("chief", "--report", env=env))
        result = self.cli("chief", "--report", env=env)
        self.assertEqual(result.returncode, 1)
        self.assertIn("try again in a minute", result.stderr)

    def test_print_and_help_neither_check_nor_record(self):
        self.stub_liveness(live_convs=["old-chief"], live_panes=["block:old"])
        self.record()
        for args in (["-p", "hi"], ["--help"]):
            self.assertNotIn("--session-id", self.launched(self.cli("chief", "--report", *args)))
        self.assertEqual(self.recorded()["conv"], "claude-code:old-chief")

    def test_continue_and_the_picker_are_refused(self):
        self.stub_liveness()
        for args in (["--continue"], ["-c"], ["--resume"], ["--resume", "--verbose"]):
            result = self.cli("chief", "--report", *args)
            self.assertEqual(result.returncode, 1, args)
            self.assertIn("name the conversation", result.stderr)

    def test_a_malformed_record_does_not_block(self):
        self.stub_liveness()
        (self.root / "ledger").mkdir()
        (self.root / "ledger" / "chief.json").write_text('{"conv": "claude-code:x", "cwd": 1}')
        self.launched(self.cli("chief", "--report"))

    def test_a_second_chief_is_refused_while_the_first_lives(self):
        self.stub_liveness(live_convs=["old-chief"], live_panes=["block:old"])
        self.record()
        result = self.cli("chief", "--report")
        self.assertEqual((result.returncode, result.stdout), (1, ""))
        for want in ("already has a live chief", "claude-code:old-chief", "me/old-chief@mini",
                     "session:chief", "block:old", "claude --resume old-chief"):
            self.assertIn(want, result.stderr)
        self.assertEqual(self.recorded()["conv"], "claude-code:old-chief")

    def test_a_live_chief_in_another_pane_still_refuses(self):
        self.stub_liveness(live_convs=["old-chief"])
        self.record()
        self.assertEqual(self.cli("chief", "--report").returncode, 1)

    def test_a_dead_chief_does_not_block_and_its_resume_is_offered(self):
        self.stub_liveness()
        self.record()
        result = self.cli("chief", "--report")
        args = self.launched(result)
        self.assertIn("cos chief --resume old-chief", result.stderr)
        self.assertEqual(self.recorded()["conv"], "claude-code:" + args[args.index("--session-id") + 1])

    def test_a_dead_chief_in_this_pane_does_not_block(self):
        self.stub_liveness(live_panes=["block:first"])
        self.record(pane="block:first")
        self.launched(self.cli("chief", "--report"))

    def test_unreadable_liveness_refuses(self):
        self.stub_liveness(live_panes=["block:old"], reason_fails=True)
        self.record()
        result = self.cli("chief", "--report")
        self.assertEqual(result.returncode, 1)
        self.assertIn("cannot tell", result.stderr)
        self.assertNotIn("COS_CHIEF_FORCE", result.stderr)

    def test_resuming_the_ledgers_chief_is_allowed(self):
        self.stub_liveness(live_convs=["old-chief"], live_panes=["block:old"])
        self.record()
        args = self.launched(self.cli("chief", "--report", "--resume", "old-chief"))
        self.assertNotIn("--session-id", args)
        self.assertEqual(self.recorded()["conv"], "claude-code:old-chief")
        self.assertEqual(self.recorded()["pane"], "block:first")

    def test_resuming_another_conversation_is_refused_while_the_chief_lives(self):
        self.stub_liveness(live_convs=["old-chief"], live_panes=["block:old"])
        self.record()
        for args in (["--resume", "other"], ["-r", "other"], ["--resume=other"], ["--continue"]):
            self.assertEqual(self.cli("chief", "--report", *args).returncode, 1, args)

    def test_forking_the_chief_gets_its_own_session_id(self):
        self.stub_liveness()
        args = self.launched(self.cli("chief", "--report", "--resume", "old", "--fork-session"))
        self.assertEqual(self.recorded()["conv"], "claude-code:" + args[args.index("--session-id") + 1])

    def test_the_escape_hatch_starts_a_second_chief_and_keeps_the_record(self):
        self.stub_liveness(live_convs=["old-chief"], live_panes=["block:old"])
        self.record()
        args = self.launched(self.cli("chief", "--report", env=dict(self.env, COS_CHIEF_FORCE="1")))
        self.assertIn("--session-id", args)
        self.assertEqual(self.recorded()["conv"], "claude-code:old-chief")

    def test_the_escape_hatch_records_a_chief_when_none_lives(self):
        self.stub_liveness()
        self.record()
        args = self.launched(self.cli("chief", "--report", env=dict(self.env, COS_CHIEF_FORCE="1")))
        self.assertEqual(self.recorded()["conv"], "claude-code:" + args[args.index("--session-id") + 1])
