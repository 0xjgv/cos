import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

import stubs

ROOT = Path(__file__).resolve().parents[1]
CLI = [sys.executable, "-m", "cos.cli"]
sys.path.insert(0, str(ROOT / "cos/bin"))
import asker  # noqa: E402
import leadpane  # noqa: E402

# A fake Rex: one session, one tab, its panes in rex.json (beside this stub or its bin/); each call is logged there.
FAKE_REX = """#!{python} -S
import json, os, sys
d = os.path.dirname(os.path.abspath(__file__))
path = os.path.join(os.path.dirname(d) if os.path.basename(d) == "bin" else d, "rex.json")
st = json.load(open(path))
args = [a for a in sys.argv[1:] if a != "--autostart=false"]
if args[:1] == ["--timeout"]:
    args = args[2:]
st["log"].append(args)
blocks = st["blocks"]
def opt(name):
    return args[args.index(name) + 1] if name in args else None
def missing(target):
    print('Error: block target "%s" not found' % target, file=sys.stderr)
    sys.exit(1)
out = None
if args[:2] == ["session", "inspect"]:
    if args[2] not in blocks and args[2] != "session:s":
        json.dump(st, open(path, "w"))
        missing(args[2])
    out = {{"session_id": "session:s", "windows": [{{"window_id": "window:w", "layers": [{{"blocks": [
        {{"block_id": b, "label": v["label"]}} for b, v in blocks.items()]}}]}}]}}
elif args[:2] == ["block", "call"]:
    b = blocks.get(opt("-b")) or missing(opt("-b"))
    out = {{"foreground": {{"name": b["fg"]}}}} if args[-1] == "process" else {{"records": []}}
elif args[:2] == ["block", "close"]:
    blocks.pop(args[-1], None) if args[-1] in blocks else missing(args[-1])
elif args[:1] == ["split"]:
    new = "block:pane%d" % len(st["log"])
    blocks[new] = {{"label": opt("--label"), "fg": "python3.9"}}
    out = {{"block_ids": [new]}}
json.dump(st, open(path, "w"))
if out is not None:
    print(json.dumps(out))
"""


def stub(folder, name, body):
    stubs.link(Path(folder) / name, body)


# What the launching shell may carry from another session: the asker gets none of it.
INHERITED = {"CLAUDECODE": "1", "CLAUDE_CODE_SESSION_ID": "outer", "REASON_NETWORK_AGENT": "claude-code",
             "REASON_NETWORK_SESSION": "outer", "COS_PROFILE": "p", "COS_TERMS": "0123456789abcdef"}


class AskerTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="cos asker ")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.ledger = self.root / "state" / "cos-x"
        self.ledger.mkdir(parents=True)
        (self.ledger / "events.jsonl").write_text("")
        self.script("ledger", f'#!/bin/sh\nexec {sys.executable} -c "import sys; sys.path.insert(0, {str(ROOT)!r}); '
                              f'from cos.ledger.cli import main; sys.exit(main())" "$@"\n')
        # claude reports its argv, its environment's identity and role variables, its pid and cwd; with STUB_HOLD it
        # stays until a line comes on its stdin.
        self.report = self.root / "claude.json"
        self.script("claude", f"""#!{sys.executable} -S
import json, os, sys
keys = {sorted([*INHERITED, "LEDGER_DIR", "LEDGER_AS", "COS_ROLE"])!r}
out = {{"argv": sys.argv[1:], "env": {{k: os.environ.get(k) for k in keys}}, "pid": os.getpid(), "cwd": os.getcwd(),
        "state": os.environ.get("COS_STATE")}}
open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "claude.json"), "w").write(json.dumps(out))
if os.environ.get("STUB_HOLD"):
    print("ready", flush=True)
    sys.stdin.readline()
""")
        self.env = {k: v for k, v in os.environ.items() if k not in ("LEDGER_AS", "COS_ROLE", "STUB_HOLD")}
        self.env.update(INHERITED, PATH=f"{self.bin}:{os.environ['PATH']}", PYTHONPATH=str(ROOT),
                        LEDGER_DIR=str(self.ledger), REX_BLOCK="block:a")

    def script(self, name, source):
        stubs.link(self.bin / name, source)

    def cos(self, *args, env=None, timeout=30):
        return subprocess.run([*CLI, *args], env=env or self.env, cwd=self.root, capture_output=True, text=True,
                              timeout=timeout)

    def recorded(self):
        return json.loads((self.ledger / "asker.json").read_text())

    def ask(self, text):
        """An ask to the human with no task, as the chief files one: its queue id."""
        path = self.ledger / "events.jsonl"
        seq = len(path.read_text().splitlines()) + 1
        with path.open("a") as f:
            f.write(json.dumps({"seq": seq, "v": 3, "at": "2026-12-01T00:00:00Z", "actor": "driver", "kind": "ask",
                                "task": None, "to": "human", "text": text, "options": []}) + "\n")
        return f"cos-x:ask:#{seq}"

    def waited(self, session, timeout=30):
        """The queue ids of what `cos asker --wait` printed in conversation session."""
        got = self.cos("asker", "--wait", env=dict(self.env, CLAUDE_CODE_SESSION_ID=session), timeout=timeout)
        self.assertEqual((got.returncode, got.stderr), (0, ""))
        return [q["question"].rsplit("[cos ", 1)[1].rstrip("]") for q in json.loads(got.stdout)]

    def test_the_asker_is_claude_on_haiku_with_remote_control_its_hooks_and_loop_recorded_by_pid(self):
        result = self.cos("asker")
        self.assertEqual(result.returncode, 0, result.stderr)
        got = json.loads(self.report.read_text())
        argv, env = got["argv"], got["env"]
        conv = argv[argv.index("--session-id") + 1]
        self.assertEqual(argv[argv.index("--model") + 1], "haiku")
        # Its calls carry only its loop's tools, no MCP server and no settings file, plugin or memory.
        self.assertEqual(argv[argv.index("--tools") + 1], "Bash,AskUserQuestion")
        self.assertEqual(argv[argv.index("--setting-sources") + 1], "")
        self.assertIn("--strict-mcp-config", argv)
        self.assertNotIn("--mcp-config", argv)
        self.assertNotIn("--bare", argv)  # it would skip the hooks below
        self.assertNotIn("--append-system-prompt", argv)  # its prompt replaces Claude Code's
        self.assertEqual(argv[argv.index("--remote-control") + 1], "cos-x decisions")
        self.assertEqual(argv[argv.index("--system-prompt") + 1], (ROOT / "cos/agents/asker.md").read_text())
        self.assertEqual(argv[-2:], ["--dangerously-skip-permissions", "Start the loop."])
        hook = {"type": "command", "command": "cos claim-hook --harness claude-code || true", "timeout": 900}
        self.assertEqual(json.loads(argv[argv.index("--settings") + 1]), {"hooks": {
            "PreToolUse": [{"matcher": "Bash|AskUserQuestion", "hooks": [hook]}],
            "PostToolUse": [{"matcher": "AskUserQuestion", "hooks": [hook]}]},
            "skipDangerousModePermissionPrompt": True, "agentPushNotifEnabled": True, "advisorModel": "off",
            "autoMemoryEnabled": False, "enabledPlugins": {"cc-plugin-easel@builtin": False},
            "disableAgentView": True})
        self.assertEqual(env, {**{k: None for k in INHERITED}, "LEDGER_DIR": str(self.ledger), "LEDGER_AS": "driver",
                               "COS_ROLE": "asker"})
        # exec keeps the pid: the record names claude's own process, which ledger decide --dialog looks for.
        rec = self.recorded()
        self.assertEqual([p["pid"] for p in rec["procs"]], [got["pid"]])
        self.assertTrue(rec["procs"][0]["start"])
        self.assertEqual((rec["conv"], rec["pane"], rec["cwd"]), (conv, "block:a", str(self.root)))

    def test_it_records_the_claude_config_it_runs_on_none_for_the_default_account(self):
        # `cos chief` opens it there again, whatever account its chief records.
        bare = {k: v for k, v in self.env.items() if k != "CLAUDE_CONFIG_DIR"}
        for env, want in ((dict(bare, CLAUDE_CONFIG_DIR="/cfg-work"), "/cfg-work"), (bare, None),
                          (dict(bare, CLAUDE_CONFIG_DIR=""), None)):
            got = self.cos("asker", env=env)
            self.assertEqual(got.returncode, 0, got.stderr)
            self.assertEqual(self.recorded()["config"], want, env.get("CLAUDE_CONFIG_DIR"))

    def test_the_askers_pane_command_hands_it_the_state_root_of_whoever_opens_it(self):
        # Its opener, a chief, resolves its state root from XDG_STATE_HOME; the pane's shell would
        # resolve another, where the cos verify records the chief's queue reads are not.
        opener = {k: v for k, v in self.env.items() if k != "COS_STATE"}
        opener["XDG_STATE_HOME"] = str(self.root / "xdg")
        code = (f"import json, sys; sys.path.insert(0, {str(ROOT / 'cos/bin')!r}); import asker; "
                f"print(json.dumps(asker.command({str(self.ledger)!r}, None)))")
        argv = json.loads(subprocess.run([sys.executable, "-c", code], env=opener, capture_output=True, text=True,
                                         check=True).stdout)
        self.script("cos", f'#!/bin/sh\nexec {sys.executable} -m cos.cli "$@"\n')
        got = subprocess.run(argv, env=dict(self.env, COS_STATE=str(self.root / "pane")), cwd=self.root,
                             capture_output=True, text=True, timeout=30)
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertEqual(json.loads(self.report.read_text())["state"], str(self.root / "xdg/cos"))

    def test_a_second_asker_is_refused_while_the_first_runs_and_starts_once_it_exits(self):
        first = subprocess.Popen([*CLI, "asker"], env=dict(self.env, STUB_HOLD="1"), cwd=self.root,
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.addCleanup(lambda: first.poll() is None and first.kill())
        self.assertEqual(first.stdout.readline(), "ready\n")
        held = self.recorded()
        second = self.cos("asker", env=dict(self.env, REX_BLOCK="block:b"))
        self.assertEqual((second.returncode, second.stdout), (1, ""))
        self.assertIn(f"cos asker: cos-x already has a live asker: pid {first.pid}, conversation {held['conv']}, "
                      "Rex pane block:a", second.stderr)
        self.assertEqual(self.recorded(), held)
        first.communicate("\n", timeout=10)
        third = self.cos("asker")
        self.assertEqual(third.returncode, 0, third.stderr)
        self.assertNotEqual(self.recorded()["conv"], held["conv"])

    def test_it_is_refused_when_ps_cannot_read_its_own_start_time(self):
        # A record with no start time names no process live() can match, so a second asker would start beside it.
        self.script("ps", "#!/bin/sh\necho 'ps: broken' >&2\nexit 2\n")
        got = self.cos("asker")
        self.assertEqual((got.returncode, got.stdout), (1, ""))
        self.assertIn("cos asker: cannot read this process's start time (ps failed)", got.stderr)
        self.assertFalse(self.report.exists())
        self.assertFalse((self.ledger / "asker.json").exists())

    def test_a_launch_whose_claude_fails_to_start_puts_back_the_record_it_replaced(self):
        # The earlier asker's record keeps its account, which `cos chief` opens the asker on again.
        code = (f"import os, sys; sys.path.insert(0, {str(ROOT / 'cos/bin')!r}); import asker\n"
                "def failed(*args):\n"
                "    raise FileNotFoundError(2, 'No such file or directory', 'claude')\n"
                "os.execvpe = failed\n"
                "sys.exit(asker.main([]))")
        record = self.ledger / "asker.json"
        earlier = json.dumps({"procs": [{"pid": 4194306, "start": "x"}], "conv": "old", "pane": "block:a",
                              "cwd": str(self.root), "config": "/cfg-work"}).encode()
        for before in (None, earlier):
            if before:
                record.write_bytes(before)
            got = subprocess.run([sys.executable, "-c", code], env=self.env, cwd=self.root, capture_output=True,
                                 text=True, timeout=30)
            self.assertEqual((got.returncode, got.stdout), (1, ""))
            self.assertIn("cos asker: [Errno 2] No such file or directory: 'claude'", got.stderr)
            self.assertEqual(record.read_bytes() if record.exists() else None, before)

    def test_wait_prints_the_first_decision_its_conversation_has_not_asked_and_blocks_until_one_waits(self):
        port, deploy = self.ask("Which port?"), self.ask("Deploy now?")
        self.assertEqual(self.waited("s1"), [port])
        # The questions its hook recorded as asked (claim.asks) are skipped; another conversation's are not.
        (self.ledger / "asks").mkdir(exist_ok=True)
        question = json.loads(self.cos("asker", "--wait", env=dict(self.env, CLAUDE_CODE_SESSION_ID="s1")).stdout)
        (self.ledger / "asks/s1.json").write_text(json.dumps({"cleared": [], "ids": {}, "asked": question}))
        self.assertEqual(self.waited("s1"), [deploy])
        self.assertEqual(self.waited("s2"), [port])
        question += json.loads(self.cos("asker", "--wait", env=dict(self.env, CLAUDE_CODE_SESSION_ID="s1")).stdout)
        (self.ledger / "asks/s1.json").write_text(json.dumps({"cleared": [], "ids": {}, "asked": question}))
        # Nothing it has not asked waits: it waits, reading the ledger again once its events change.
        code = (f"import sys; sys.path.insert(0, {str(ROOT / 'cos/bin')!r}); import asker; asker.TICK_S = 0.05; "
                "sys.exit(asker.main(['--wait']))")
        waiting = subprocess.Popen([sys.executable, "-c", code], env=dict(self.env, CLAUDE_CODE_SESSION_ID="s1"),
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.addCleanup(lambda: waiting.poll() is None and waiting.kill())
        time.sleep(1)
        self.assertIsNone(waiting.poll())
        rotate = self.ask("Rotate keys?")
        out, err = waiting.communicate(timeout=30)
        self.assertEqual((waiting.returncode, err), (0, ""))
        self.assertEqual([q["question"] for q in json.loads(out)], [f"Rotate keys? [cos {rotate}]"])

    def test_an_asker_moved_to_another_account_mid_dialog_asks_that_question_again(self):
        port = self.ask("Which port?")
        first = subprocess.Popen([*CLI, "asker"], env=dict(self.env, STUB_HOLD="1", CLAUDE_CONFIG_DIR="/cfg-work"),
                                 cwd=self.root, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                 text=True)
        self.addCleanup(lambda: first.poll() is None and first.kill())
        self.assertEqual(first.stdout.readline(), "ready\n")
        held = self.recorded()
        # Its dialog shows the question: its PreToolUse cleared the call, and no PostToolUse recorded an answer.
        question = json.loads(self.cos("asker", "--wait", env=dict(self.env, CLAUDE_CODE_SESSION_ID=held["conv"])).stdout)
        (self.ledger / "asks").mkdir(exist_ok=True)
        (self.ledger / "asks" / f"{held['conv']}.json").write_text(json.dumps(
            {"cleared": ["toolu_1"], "ids": {"toolu_1": [port]}, "answering": [], "asked": question}))
        self.script("rex", FAKE_REX.format(python=sys.executable))
        (self.root / "rex.json").write_text(json.dumps({"blocks": {
            "block:chief": {"label": "chief", "fg": "claude"}, "block:a": {"label": "cos-asker:cos-x", "fg": "claude"}},
            "log": []}))
        code = (f"import sys; sys.path.insert(0, {str(ROOT / 'cos/bin')!r}); import asker; "
                f"print(asker.open_pane({str(self.ledger)!r}, 'block:chief', {str(self.root)!r}, '/cfg-personal')[1])")
        # Reaped the moment it exits, as its pane's shell would: a zombie keeps its pid and start time in ps.
        reaper = threading.Thread(target=first.wait, daemon=True)
        reaper.start()
        moved = subprocess.run([sys.executable, "-c", code], env=self.env, capture_output=True, text=True, timeout=60)
        self.assertEqual((moved.returncode, moved.stdout, moved.stderr), (0, "moved\n", ""))
        reaper.join(timeout=10)
        self.assertEqual(first.returncode, -15)
        self.assertEqual(self.calls_of("block", "close"), [["block", "close", "-s", "block:a", "block:a"]])
        # The new pane's `cos asker`, on the chief's account: the stopped one no longer holds the ledger.
        second = self.cos("asker", env=dict(self.env, CLAUDE_CONFIG_DIR="/cfg-personal"))
        self.assertEqual(second.returncode, 0, second.stderr)
        rec = self.recorded()
        self.assertEqual(rec["config"], "/cfg-personal")
        self.assertNotEqual(rec["conv"], held["conv"])
        self.assertEqual(self.waited(rec["conv"]), [port])

    def calls_of(self, *verb):
        return [a for a in json.loads((self.root / "rex.json").read_text())["log"] if a[:len(verb)] == list(verb)]

    def test_wait_reads_wakes_db_once_a_minute_however_often_the_ledger_changes(self):
        reads = self.root / "reads"
        # wakes.read counts its calls and finds wakes.db unreadable, as the asks need no PR read.
        code = (f"import sys; sys.path.insert(0, {str(ROOT / 'cos/bin')!r}); import asker, wakes\n"
                "def read(timeout=5):\n"
                f"    open({str(reads)!r}, 'a').write('read\\n')\n"
                "    raise wakes.Error('down')\n"
                "wakes.read, asker.TICK_S = read, 0.05\n"
                "sys.exit(asker.main(['--wait']))")
        waiting = subprocess.Popen([sys.executable, "-c", code], env=dict(self.env, CLAUDE_CODE_SESSION_ID="s1"),
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.addCleanup(lambda: waiting.poll() is None and waiting.kill())
        events = self.ledger / "events.jsonl"
        for n in range(1, 6):  # events that hold no decision: each one read again, wakes.db not
            with events.open("a") as f:
                f.write(json.dumps({"seq": n, "v": 3, "at": "2026-12-01T00:00:00Z", "actor": "driver",
                                    "kind": "seen", "items": []}) + "\n")
            time.sleep(0.3)
        self.assertIsNone(waiting.poll())
        port = self.ask("Which port?")
        out, err = waiting.communicate(timeout=30)
        self.assertEqual((waiting.returncode, err), (0, ""))
        self.assertEqual([q["question"] for q in json.loads(out)], [f"Which port? [cos {port}]"])
        self.assertEqual(reads.read_text(), "read\n")

    def test_it_needs_a_ledger_and_wait_needs_the_askers_own_session(self):
        for args, env, want in ((["x"], self.env, "usage: cos asker [--wait]"),
                                ([], dict(self.env, LEDGER_DIR=str(self.root / "nowhere")), "LEDGER_DIR names no ledger"),
                                (["--wait"], {k: v for k, v in self.env.items() if k != "CLAUDE_CODE_SESSION_ID"},
                                 "no CLAUDE_CODE_SESSION_ID")):
            got = self.cos("asker", *args, env=env)
            self.assertEqual((got.returncode, got.stdout), (2, ""), args)
            self.assertIn(want, got.stderr)
        self.assertFalse(self.report.exists())
        self.assertFalse((self.ledger / "asker.json").exists())


class Open(unittest.TestCase):
    """The asker's pane: opened on the chief's right once, reused while it runs, replaced when it is a husk."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.state = self.tmp / "rex.json"
        self.rex({"block:chief": {"label": "chief", "fg": "claude"}})
        stub(self.tmp, "rex", FAKE_REX.format(python=sys.executable))
        path = os.environ["PATH"]
        os.environ["PATH"] = f"{self.tmp}:{path}"
        self.addCleanup(os.environ.__setitem__, "PATH", path)
        self.ledger = str(self.tmp / "state/cos-x")
        Path(self.ledger).mkdir(parents=True)

    def rex(self, blocks):
        self.state.write_text(json.dumps({"blocks": blocks, "log": []}))

    def calls(self, verb):
        return [a for a in json.loads(self.state.read_text())["log"] if a[:len(verb)] == verb]

    def test_it_opens_a_third_of_the_chiefs_pane_on_its_right_unfocused_and_reuses_it(self):
        block, how = asker.open_pane(self.ledger, "block:chief", "/repo", None)
        self.assertEqual(how, "opened")
        split, = self.calls(["split"])
        self.assertEqual(split[:split.index("--")],
                         ["split", "-s", "session:s", "-b", "block:chief", "--split=right", "--ratio", "33",
                          "--cwd", "/repo", "--label", "cos-asker:cos-x", "--focus=false", "--json"])
        self.assertEqual(split[split.index("--") + 1:], asker.command(self.ledger, None))
        # A resume, a second launch: the live pane stays, and no second one opens.
        self.assertEqual(asker.open_pane(self.ledger, "block:chief", "/repo", None), (block, "reused"))
        self.assertEqual(len(self.calls(["split"])), 1)
        self.assertEqual(self.calls(["block", "close"]), [])

    def test_a_husk_with_its_label_is_closed_and_replaced(self):
        self.rex({"block:chief": {"label": "chief", "fg": "claude"},
                  "block:husk": {"label": "cos-asker:cos-x", "fg": "zsh"},
                  "block:other": {"label": "cos-asker:cos-y", "fg": "python3.9"}})
        block, how = asker.open_pane(self.ledger, "block:chief", "/repo", None)
        self.assertEqual(how, "replaced")
        self.assertEqual(self.calls(["block", "close"]), [["block", "close", "-s", "session:s", "block:husk"]])
        self.assertEqual(len(self.calls(["split"])), 1)
        self.assertNotIn("block:husk", json.loads(self.state.read_text())["blocks"])
        self.assertIn("block:other", json.loads(self.state.read_text())["blocks"])

    def test_a_chief_pane_rex_does_not_know_is_an_error(self):
        with self.assertRaises(leadpane.Error):
            asker.open_pane(self.ledger, "block:gone", "/repo", None)
        self.assertEqual(self.calls(["split"]), [])

    def test_a_stop_whose_record_another_asker_took_closes_no_pane_and_goes_on_only_once_that_one_exited(self):
        # The stopped asker's processes are already gone (none to signal); asker.json now names another asker.
        old = {"procs": [{"pid": 4194306, "start": "x"}], "conv": "old", "pane": "block:old", "config": "/cfg-work"}
        self.rex({"block:chief": {"label": "chief", "fg": "claude"}, "block:old": {"label": "cos-asker:cos-x", "fg": "claude"}})
        record = Path(self.ledger) / "asker.json"
        start = subprocess.run(["ps", "-o", "lstart=", "-p", str(os.getpid())], capture_output=True, text=True,
                               env=dict(os.environ, TZ="UTC", LC_ALL="C")).stdout.strip()
        for newer, raises in (({"pid": 4194307, "start": "y"}, False), ({"pid": os.getpid(), "start": start}, True)):
            with self.subTest(raises=raises):
                record.write_text(json.dumps(dict(old, procs=[newer], conv="newer", pane="block:newer")))
                if raises:
                    with self.assertRaisesRegex(leadpane.Error, "another asker started"):
                        asker.stop(self.ledger, old, [], "block:chief")
                else:
                    self.assertIsNone(asker.stop(self.ledger, old, [], "block:chief"))
                self.assertEqual(self.calls(["block", "close"]), [])
        # Its own record still in place: its pane is closed.
        record.write_text(json.dumps(old))
        asker.stop(self.ledger, old, [], "block:chief")
        self.assertEqual(self.calls(["block", "close"]), [["block", "close", "-s", "block:old", "block:old"]])

    def test_restart_stale_never_selects_it(self):
        # restart-stale types only into rex-agents workers, which rex-agents finds by this label prefix.
        self.assertFalse(asker.label(self.ledger).startswith(leadpane.WORKER))


if __name__ == "__main__":
    unittest.main()
