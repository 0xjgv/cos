import http.server
import json
import os
import shlex
import shutil
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock
for _key in ("LEDGER_DIR", "LEDGER_AS"):
    os.environ.pop(_key, None)
from test_side import FAKE_REX  # noqa: E402  (the stateful fake Rex `cos side --open` meets)


ROOT = Path(__file__).resolve().parents[1]
CLI = [sys.executable, "-m", "cos.cli"]
sys.path.insert(0, str(ROOT))
from cos.bin import terms  # noqa: E402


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
                        COS_RESTATE_INGRESS="http://127.0.0.1:9", CLAUDE_CONFIG_DIR=str(self.root / "config"),
                        HOME=str(self.root / "home"))
        # A chief makes its repo's memory folder under the state root: this test's HOME holds it.
        for key in ("LEDGER_AS", "COS_CHIEF_FORCE", "COS_STATE", "XDG_STATE_HOME"):
            self.env.pop(key, None)
        (self.root / "home").mkdir()
        self.stub_reason()
        # Rex: the chief's tab holds its pane alone; each call is logged, and a split opens block:side.
        self.script("rex", f"""#!{sys.executable}
import json, sys
open({str(self.root / "rex.log")!r}, "a").write(json.dumps(sys.argv[1:]) + "\\n")
if "inspect" in sys.argv:
    print(json.dumps({{"session_id": "session:chief-tests", "windows": [{{"window_id": "window:1", "layers": [
        {{"blocks": [{{"block_id": "block:first", "label": "chief"}}]}}]}}]}}))
elif "split" in sys.argv:
    print(json.dumps({{"block_ids": ["block:side"]}}))
""")
        self.script("claude", f"""#!{sys.executable}
import os
import json
from pathlib import Path
import sys
if "--report" in sys.argv:
    print(json.dumps([sys.argv[1:], os.environ["LEDGER_DIR"], os.environ["LEDGER_AS"],
                      os.environ["COS_ROLE"], os.environ.get("COS_PROFILE"), os.environ.get("COS_TERMS")]))
    Path({str(self.root / "env.json")!r}).write_text(json.dumps(
        {{k: os.environ.get(k) for k in ("CLAUDE_CONFIG_DIR", "COS_CHIEF_REVIVE", "COS_CHIEF_PROMPT")}}))
if "--hold" not in sys.argv:
    raise SystemExit(0)
conv = next(sys.argv[i + 1] for i, a in enumerate(sys.argv) if a in ("--session-id", "--resume"))
sessions = Path(os.environ["CLAUDE_CONFIG_DIR"]) / "sessions"
sessions.mkdir(parents=True, exist_ok=True)
(sessions / f"{{os.getpid()}}.json").write_text(json.dumps({{"sessionId": conv}}))
(Path(os.environ["LEDGER_DIR"]) / "ready").touch()
print("ready", flush=True)
sys.stdin.readline()
""")

    def stub_agy(self):
        """agy prints its argv, the identity and role variables it got, and the ledger; reason-network setup writes
        the Antigravity MCP server and hooks under the HOME it runs with, as Reason's does."""
        self.script("agy", f"""#!{sys.executable}
import json, os, sys
keys = ("CLAUDECODE", "CLAUDE_CODE_SESSION_ID", "CODEX_THREAD_ID", "ANTIGRAVITY_CONVERSATION_ID",
        "REASON_NETWORK_AGENT", "REASON_NETWORK_SESSION", "COS_ROLE", "LEDGER_AS", "COS_PROFILE", "COS_TERMS")
print(json.dumps([sys.argv[1:], {{k: os.environ.get(k) for k in keys}}, os.environ["LEDGER_DIR"]]))
""")
        self.script("reason-network", f"""#!{sys.executable}
import json, os, sys
from pathlib import Path
open({str(self.root / "reason.log")!r}, "a").write(" ".join(sys.argv[1:]) + " HOME=" + os.environ["HOME"]
    + "".join(f" {{k}}=" + os.environ[k] for k in ("CLAUDE_CONFIG_DIR", "CODEX_HOME", "XDG_CONFIG_HOME") if k in os.environ)
    + "\\n")
if sys.argv[1:] == ["setup", "--no-service"]:
    config = Path(os.environ["HOME"]) / ".gemini" / "config"
    if config.is_dir():
        (config / "mcp_config.json").write_text(json.dumps({{"mcpServers": {{"reason-network": {{
            "command": "/r/reason-network", "args": ["mcp"], "env": {{"REASON_NETWORK_AGENT": "antigravity"}}}}}}}}))
        (config / "hooks.json").write_text(json.dumps({{"reason-network": {{"enabled": True,
            "Stop": [{{"type": "command", "command": "/r/reason-network hook antigravity stop", "timeout": 15}}]}}}}))
""")
        # No Rex pane, so no doorbell outlives a test; the doorbell's own test sets one.
        self.env.update(REASON_NETWORK=str(self.bin / "reason-network"), REX_BLOCK="")

    def agy_files(self):
        base = self.root / "ledger" / "agy" / ".agents"
        plugin = base / "plugins" / "cos-chief"
        read = lambda f: json.loads((plugin / f).read_text()) if (plugin / f).exists() else None
        return (base / "agents" / "cos-chief.md").read_text(), read("hooks.json"), read("mcp_config.json")

    def test_an_agy_chief_runs_agy_with_its_agent_and_skips_permissions_with_no_inherited_identity(self):
        self.stub_agy()
        env = dict(self.env, CLAUDECODE="1", CLAUDE_CODE_SESSION_ID="outer", CODEX_THREAD_ID="t",
                   ANTIGRAVITY_CONVERSATION_ID="g-0", REASON_NETWORK_AGENT="claude-code", REASON_NETWORK_SESSION="outer",
                   COS_PROFILE="p", COS_TERMS="0123456789abcdef")
        result = self.cli("chief", "--harness", "agy", "--report", env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        args, got, ledger = json.loads(result.stdout.splitlines()[-1])
        self.assertEqual(args, ["--add-dir", str(Path(ledger) / "agy"), "--agent", "cos-chief",
                                "--model", "gemini-4-neon-xhigh", "--dangerously-skip-permissions",
                                "--settings", '{"verbosity": "low"}', "--report"])
        self.assertEqual(got, {"CLAUDECODE": None, "CLAUDE_CODE_SESSION_ID": None, "CODEX_THREAD_ID": None,
                               "ANTIGRAVITY_CONVERSATION_ID": None, "REASON_NETWORK_AGENT": None,
                               "REASON_NETWORK_SESSION": None, "COS_ROLE": "chief", "LEDGER_AS": "driver",
                               "COS_PROFILE": None, "COS_TERMS": None})
        agent, hooks, mcp = self.agy_files()
        self.assertTrue(agent.startswith("---\nname: cos-chief\n"), agent[:200])
        self.assertIn("mainAgent: true", agent)
        self.assertIn("# Chief of staff", agent)
        self.assertIn("antigravity:$ANTIGRAVITY_CONVERSATION_ID", agent)
        cos_hooks = hooks["cos"]
        self.assertEqual({e: [h["command"] for g in cos_hooks[e] for h in g.get("hooks", [g])] for e in cos_hooks},
                         {e: ["cos claim-hook --harness antigravity || true"]
                          for e in ("SessionStart", "PreInvocation", "PreToolUse", "PostToolUse", "Stop")})
        self.assertEqual([g["matcher"] for e in ("PreToolUse", "PostToolUse") for g in cos_hooks[e]],
                         ["run_command", "run_command"])
        rec = self.recorded()
        self.assertEqual((rec["harness"], rec["conv"], rec["config"]), ("agy", None, None))

    def test_an_agy_chief_takes_reasons_antigravity_setup_from_reason_unless_the_user_has_it(self):
        self.stub_agy()
        self.launched(self.cli("chief", "--harness", "agy", "--report", env=dict(
            self.env, CODEX_HOME=str(self.root / "codex"), XDG_CONFIG_HOME=str(self.root / "xdg"))))
        _, hooks, mcp = self.agy_files()
        self.assertEqual(mcp, {"mcpServers": {"reason-network": {"command": "/r/reason-network", "args": ["mcp"],
                                                                 "env": {"REASON_NETWORK_AGENT": "antigravity"}}}})
        self.assertEqual(hooks["reason-network"]["Stop"][0]["command"], "/r/reason-network hook antigravity stop")
        setup = (self.root / "reason.log").read_text().splitlines()
        self.assertEqual(len(setup), 1)
        self.assertTrue(setup[0].startswith("setup --no-service HOME=") and str(self.root / "home") not in setup[0], setup)
        for var in ("CLAUDE_CONFIG_DIR=", "CODEX_HOME=", "XDG_CONFIG_HOME="):
            self.assertNotIn(var, setup[0])
        mine = self.root / "home" / ".gemini" / "config"
        mine.mkdir(parents=True)
        (mine / "mcp_config.json").write_text(json.dumps({"mcpServers": {"reason-network": {"command": "x"}}}))
        (self.root / "reason.log").unlink()
        self.launched(self.cli("chief", "--harness", "agy", "--report"))
        _, hooks, mcp = self.agy_files()
        self.assertEqual((mcp, sorted(hooks)), (None, ["cos"]))
        self.assertFalse((self.root / "reason.log").exists())

    def test_a_resumed_agy_chief_records_its_conversation_and_opens_with_a_turn_so_reason_lists_it(self):
        self.stub_agy()
        for flag in ("--resume", "--conversation", "-r"):
            args = self.launched(self.cli("chief", "--harness", "agy", "--report", flag, "g-1"))
            self.assertEqual(args[args.index(flag) + 1], "g-1")
            self.assertEqual(self.recorded()["conv"], "g-1")
            self.assertEqual(args[-2:], ["-i", "cos: this chief resumed; read the mail Reason hands you and your ledger "
                                               "inbox."])
        args = self.launched(self.cli("chief", "--harness", "agy", "--report", "--resume", "g-1", "-i", "mine"))
        self.assertEqual(args.count("-i"), 1)
        self.assertNotIn("-i", self.launched(self.cli("chief", "--harness", "agy", "--report")))

    def test_a_live_agy_chief_refuses_another_and_names_its_resume(self):
        self.stub_agy()
        self.record(conv="g-1", harness="agy", config=None)
        result = self.cli("chief", "--harness", "agy", "--report")
        self.assertEqual(result.returncode, 1)
        self.assertIn("conversation g-1", result.stderr)
        self.assertIn("cos chief --harness agy --resume g-1", result.stderr)
        self.assertIn("plain agy: cd ", result.stderr)
        self.assertIn("agy --conversation g-1", result.stderr)
        self.assertNotIn("CLAUDE_CONFIG_DIR", result.stderr)

    def test_an_agy_chief_in_rex_rings_a_doorbell_that_ends_with_it(self):
        self.stub_agy()
        log = self.root / "ledger" / "agy" / "doorbell.log"
        # The stub notes its pid, which the doorbell keeps through each exec, so the test can wait for its end: a pid
        # whose command still names this ledger. One left running is killed before the temp dir goes, since it
        # writes Python's bytecode cache into the temporary HOME.
        pids, ledger = self.root / "doorbell.pids", os.path.realpath(self.root / "ledger")
        command = lambda p: subprocess.run(["ps", "-ww", "-o", "command=", "-p", p], capture_output=True, text=True).stdout
        found = lambda: [int(p) for p in (pids.read_text().split() if pids.exists() else []) if ledger in command(p)]
        self.addCleanup(lambda: [subprocess.run(["kill", "-KILL", str(p)]) for p in found()])
        self.script("cos", f"#!/bin/sh\necho $$ >>{shlex.quote(str(pids))}\n"
                           f"echo \"cos from PATH: $* editor=$COS_AGY_EDITOR\"\nexec {sys.executable} -m cos.cli \"$@\"\n")
        self.launched(self.cli("chief", "--harness", "agy", "--report", env=dict(self.env, REX_BLOCK="block:first")))
        self.wait_for(lambda: log.is_file() and "watching pid" in log.read_text())
        pid = self.recorded()["procs"][0]["pid"]
        self.assertIn(f"doorbell: watching pid {pid} in block:first", log.read_text())
        self.assertIn(f"cos from PATH: doorbell {ledger} {pid} block:first", log.read_text())
        # The side and asker panes opened beside the chief are never the doorbell's: it rings the chief's own pane.
        self.assertEqual([s[s.index("-b") + 1] for s in self.splits()], ["block:first"] * 2)
        self.assertNotIn("block:side", log.read_text())
        self.assertIn("editor=\n", log.read_text())
        self.wait_for(lambda: not found())
        log.unlink()
        self.launched(self.cli("chief", "--harness", "agy", "--report"))
        time.sleep(0.5)
        self.assertFalse(log.exists())
        # The editor mode a per-session --settings names reaches the doorbell, since it types vim keys by it.
        self.launched(self.cli("chief", "--harness", "agy", "--report", "--settings", '{"editorMode": "vim"}',
                               env=dict(self.env, REX_BLOCK="block:first")))
        self.wait_for(lambda: log.is_file() and "editor=vim" in log.read_text())
        self.wait_for(lambda: not found())

    def splits(self):
        log = self.root / "rex.log"
        return [a for a in map(json.loads, log.read_text().splitlines() if log.exists() else []) if "split" in a]

    def test_a_chief_in_rex_opens_its_side_pane_and_its_asker_beside_it(self):
        ledger = str((self.root / "ledger").resolve())
        env = dict(self.env, REX_BLOCK="block:chief")
        # The chief's state root, under its HOME: the asker reads the cos verify records there, whatever its pane's.
        state = f"COS_STATE={self.root / 'home/.local/state/cos'}"
        self.side_tab()
        args = self.launched(self.cli("chief", "--report", env=env))
        side, asker = self.rex_calls("split")
        side_block, = [b for b, v in json.loads(self.rex_state.read_text())["blocks"].items()
                       if v["label"] == "cos-side:ledger"]
        # The chief keeps two thirds of its tab; the right third holds the side pane and, below it, the asker.
        self.assertEqual(side[side.index("-b") + 1:side.index("--label")],
                         ["block:chief", "--split=right", "--ratio", "33"])
        self.assertEqual(asker[asker.index("-b") + 1:asker.index("--cwd")],
                         [side_block, "--split=below", "--ratio", "50"])
        self.assertEqual(side[-3:], ["cos", "side", ledger])
        self.assertEqual(self.recorded()["pane"], "block:chief")
        self.assertNotIn("--no-side", args)
        # The asker runs in the chief's directory, which Claude Code already trusts.
        self.assertEqual([asker[asker.index(f) + 1] for f in ("--cwd", "--label")],
                         [str(self.root.resolve()), "cos-asker:ledger"])
        # The chief's Claude Code config reaches the asker: the pane's login shell would start it on ~/.claude.
        self.assertEqual(asker[asker.index("--"):], ["--", "env", f"CLAUDE_CONFIG_DIR={self.root / 'config'}",
                                                     state, f"LEDGER_DIR={ledger}", "cos", "asker"])
        # --no-side skips the side pane alone: the asker, how decisions reach the human, opens on the chief's right.
        self.side_tab()
        bare = {k: v for k, v in env.items() if k != "CLAUDE_CONFIG_DIR"}
        args = self.launched(self.cli("chief", "--no-side", "--report", "--", "--no-side", env=bare))
        asker, = self.rex_calls("split")
        self.assertEqual(asker[asker.index("-b") + 1:asker.index("--cwd")],
                         ["block:chief", "--split=right", "--ratio", "33"])
        # With none, the default account: one the pane's shell sets is unset.
        self.assertEqual(asker[asker.index("--"):], ["--", "env", "-u", "CLAUDE_CONFIG_DIR", state,
                                                     f"LEDGER_DIR={ledger}", "cos", "asker"])
        # cos chief's own --no-side goes; the one after `--` is claude's, and stays.
        self.assertEqual((args.count("--no-side"), args[args.index("--"):]), (1, ["--", "--no-side"]))
        # Outside Rex, or --help first: no pane.
        self.side_tab()
        self.launched(self.cli("chief", "--report", env=dict(env, REX_BLOCK="")))
        self.cli("chief", "--help", "--report", env=env)
        self.assertEqual(self.rex_calls("split"), [])

    def test_a_chief_opens_no_asker_while_the_ledgers_asker_runs(self):
        (self.root / "ledger").mkdir()
        (self.root / "ledger" / "asker.json").write_text(json.dumps(
            {"procs": [{"pid": os.getpid(), "start": self.ps_start(os.getpid())}], "conv": "c", "pane": "block:x"}))
        self.launched(self.cli("chief", "--report"))
        self.assertEqual([s[-1] for s in self.splits()], [str((self.root / "ledger").resolve())])

    def test_a_chief_opens_its_asker_on_the_account_asker_json_records(self):
        # As cos revive --auto reopens it: the asker keeps its account, the default (null) included, whichever opens it.
        ledger, work = str((self.root / "ledger").resolve()), self.root / "work-account"
        state = f"COS_STATE={self.root / 'home/.local/state/cos'}"
        (self.root / "ledger").mkdir()
        personal = dict(self.env, CLAUDE_CONFIG_DIR=str(self.root / "personal-account"))
        for config, env in ((str(work), [f"CLAUDE_CONFIG_DIR={work}"]), (None, ["-u", "CLAUDE_CONFIG_DIR"])):
            with self.subTest(config=config):
                (self.root / "ledger" / "asker.json").write_text(json.dumps(
                    {"procs": [{"pid": 4194306, "start": "x"}], "conv": "c", "pane": "block:x", "config": config}))
                self.launched(self.cli("chief", "--report", "--fresh", env=personal))
                asker = self.splits()[-1]
                self.assertEqual(asker[asker.index("--"):],
                                 ["--", "env", *env, state, f"LEDGER_DIR={ledger}", "cos", "asker"])

    def test_a_side_pane_rex_cannot_open_warns_and_the_chief_starts(self):
        self.script("rex", "#!/bin/sh\necho 'Error: block target \"block:first\" not found' >&2\nexit 1\n")
        result = self.cli("chief", "--report")
        self.launched(result)
        self.assertIn("cos chief: warning: no side pane: ", result.stderr)
        self.assertIn("cos chief: warning: no asker pane: ", result.stderr)
        ledger = shlex.quote(str((self.root / "ledger").resolve()))
        self.assertIn(f"`LEDGER_DIR={ledger} cos asker` starts it", result.stderr)

    def side_tab(self, blocks=None):
        """tests/test_side.py's fake Rex: one tab holding the chief's pane, block:chief, and blocks
        ({block: {"label": ..., "fg": its foreground program}}); each call is logged in its state."""
        self.rex_state = self.root / "rex.json"
        self.rex_state.write_text(json.dumps({"blocks": {"block:chief": {"label": "chief", "fg": "claude"},
                                                         **(blocks or {})}, "log": []}))
        self.script("rex", FAKE_REX.format(python=sys.executable, state=str(self.rex_state)))

    def rex_calls(self, *verb):
        return [a for a in json.loads(self.rex_state.read_text())["log"] if a[:len(verb)] == list(verb)]

    def test_side_open_splits_beside_the_live_chief_of_a_named_given_or_default_ledger(self):
        ledger = os.path.realpath(self.root / "ledger")
        self.record(pane="block:chief")
        repo = self.root / "my repo"
        subprocess.run(["git", "init", "-q", repo], check=True)
        bare = {k: v for k, v in self.env.items() if k != "LEDGER_DIR"}
        cases = (("by name", ["ledger"], dict(bare, COS_STATE=str(self.root)), self.root, ledger),
                 ("by directory", [str(self.root / "ledger")], dict(self.env, LEDGER_DIR="/nonexistent"), self.root,
                  ledger),
                 ("by relative directory", ["./ledger"], bare, self.root, ledger),
                 ("LEDGER_DIR", [], self.env, self.root, ledger),
                 ("the repo's", [], dict(bare, COS_STATE=str(self.root / "state")), repo,
                  os.path.realpath(self.root / "state/cos-myrepo")))
        shutil.copytree(self.root / "ledger", self.root / "state/cos-myrepo")
        for case, args, env, cwd, want in cases:
            self.side_tab()
            result = subprocess.run([*CLI, "side", "--open", *args], env=env, cwd=cwd, capture_output=True, text=True,
                                    timeout=8)
            self.assertEqual(result.returncode, 0, (case, result.stderr))
            split, = self.rex_calls("split")
            self.assertEqual(split[split.index("-b") + 1], "block:chief", case)
            self.assertIn("--focus=false", split, case)
            self.assertEqual(split[-3:], ["cos", "side", want], case)
            block, = [b for b in json.loads(self.rex_state.read_text())["blocks"] if b != "block:chief"]
            self.assertEqual(result.stdout, f"cos side: opened {block} beside {Path(want).name}'s chief (block:chief)\n",
                             case)

    def test_side_open_reuses_a_live_side_pane_and_replaces_a_husk(self):
        self.record(pane="block:chief")
        self.side_tab({"block:old": {"label": "cos-side:ledger", "fg": "python3.9"}})
        result = self.cli("side", "--open")
        self.assertEqual((result.returncode, result.stdout),
                         (0, "cos side: reused block:old beside ledger's chief (block:chief)\n"), result.stderr)
        self.assertEqual((self.rex_calls("split"), self.rex_calls("block", "close")), ([], []))
        self.side_tab({"block:old": {"label": "cos-side:ledger", "fg": "zsh"}})
        result = self.cli("side", "--open")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.rex_calls("block", "close"), [["block", "close", "-s", "session:s", "block:old"]])
        split, = self.rex_calls("split")
        self.assertEqual(split[-3:], ["cos", "side", os.path.realpath(self.root / "ledger")])
        block, = [b for b in json.loads(self.rex_state.read_text())["blocks"] if b != "block:chief"]
        self.assertEqual(result.stdout, f"cos side: replaced {block} beside ledger's chief (block:chief)\n")

    def test_side_open_refuses_without_a_live_chief_in_a_rex_pane_and_says_how_to_get_one(self):
        self.side_tab()
        ledger = shlex.quote(os.path.realpath(self.root / "ledger"))
        resume = f"LEDGER_DIR={ledger} cos chief --resume old-chief"
        for args, rc in ((["a", "b"], 2), (["--x"], 2)):
            result = self.cli("side", "--open", *args)
            self.assertEqual((result.returncode, result.stdout), (rc, ""))
            self.assertIn("usage: cos side --open [<ledger>]", result.stderr)

        def refused(*wants, args=()):
            result = self.cli("side", "--open", *args)
            self.assertEqual((result.returncode, result.stdout), (1, ""), result.stderr)
            self.assertTrue(result.stderr.startswith("cos side: "), result.stderr)
            for want in wants:
                self.assertIn(want, result.stderr)
        refused("no ledger", "`cos chief`", args=[str(self.root / "nowhere")])
        (self.root / "ledger").mkdir()
        refused("records no chief", "`cos chief`")
        self.record(live=False, pane="block:chief", previous="older")
        refused("has exited", resume, f"LEDGER_DIR={ledger} cos chief --resume older")
        # A chief started outside Rex: no pane to split beside.
        self.record(pane=None)
        refused("outside Rex", f"`cos side {ledger}`", resume)
        # Rex does not know the chief's pane.
        self.record(pane="block:gone")
        refused("Rex has no pane block:gone", "block:gone may be gone", f"`cos side {ledger}`", resume)
        self.assertEqual(self.rex_calls("split"), [])
        self.record(pane="block:chief")
        self.script("ps", "#!/bin/sh\nexit 2\n")
        refused("cannot read whether")
        self.assertEqual(self.rex_calls("split"), [])

    def test_an_agy_chiefs_low_verbosity_merges_into_the_callers_settings(self):
        self.stub_agy()
        args = self.launched(self.cli("chief", "--harness", "agy", "--report", "--settings",
                                      '{"trustedWorkspaces": ["/x"], "editorMode": "vim"}'))
        self.assertEqual(args.count("--settings"), 1)
        self.assertEqual(json.loads(args[args.index("--settings") + 1]),
                         {"verbosity": "low", "trustedWorkspaces": ["/x"], "editorMode": "vim"})
        args = self.launched(self.cli("chief", "--harness", "agy", "--report", "--settings", '{"verbosity": "high"}'))
        self.assertEqual(json.loads(args[args.index("--settings") + 1]), {"verbosity": "high"})
        args = self.launched(self.cli("chief", "--harness", "agy", "--report", "--settings", "/s/settings.json"))
        self.assertEqual(args[-2:], ["--settings", "/s/settings.json"])
        self.assertEqual(args.count("--settings"), 2)

    def test_an_exited_agy_chief_with_no_conversation_names_agys_list(self):
        self.stub_agy()
        self.record(live=False, conv=None, harness="agy", config=None)
        result = self.cli("chief", "--harness", "agy", "--report")
        self.launched(result)
        self.assertIn("`agy conversations list` lists it", result.stderr)

    def test_a_chief_on_another_harness_keeps_its_own_ledger(self):
        """With no LEDGER_DIR, cos-<repo> is the ledger of the harness that recorded it first, live or not; a chief on
        another harness takes cos-<repo>.<harness>, and a second chief on the first's harness is refused."""
        self.stub_agy()
        state = self.root / "state"
        env = {k: v for k, v in self.env.items() if k != "LEDGER_DIR"}
        env["COS_STATE"] = str(state)
        for name in ("myrepo", "other"):
            subprocess.run(["git", "init", "-q", self.root / name], check=True)

        def chief(repo, *args):
            done = subprocess.run([*CLI, "chief", *args, "--report"], env=env, cwd=self.root / repo,
                                  capture_output=True, text=True, timeout=30)
            got = json.loads(done.stdout.splitlines()[-1]) if done.returncode == 0 else None
            return done, got and Path(got[2] if "--harness" in args else got[1])

        first = subprocess.Popen([*CLI, "chief", "--hold", "--session-id", "held"], env=env, cwd=self.root / "myrepo",
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.addCleanup(self.stop, first)
        self.wait_for(lambda: (state / "cos-myrepo" / "ready").is_file() or first.poll() is not None)
        self.assertIsNone(first.poll())
        done, ledger = chief("myrepo", "--harness", "agy")
        self.assertEqual((done.returncode, ledger), (0, state.resolve() / "cos-myrepo.agy"), done.stderr)
        self.assertIn("cos-myrepo is the claude chief's ledger; this agy chief keeps its own, cos-myrepo.agy", done.stderr)
        agy = json.loads((state / "cos-myrepo.agy" / "chief.json").read_text())
        self.assertEqual(agy["harness"], "agy")
        done, _ = chief("myrepo")
        self.assertEqual(done.returncode, 1)
        self.assertIn("cos-myrepo already has a live chief", done.stderr)
        first.communicate("\n", timeout=5)
        # Its chief gone, cos-myrepo stays the first harness's: the tasks it holds wait for that chief.
        self.assertEqual(chief("myrepo", "--harness", "agy")[1], state.resolve() / "cos-myrepo.agy")
        self.assertEqual(chief("myrepo")[1], state.resolve() / "cos-myrepo")
        self.assertEqual(chief("other", "--harness", "agy")[1], state.resolve() / "cos-other")
        self.assertEqual(chief("other")[1], state.resolve() / "cos-other.claude")
        # A ledger this build cannot read the chief of (cos 0.9's chief.json or chief.lock, or tasks alone) is a
        # Claude chief's, since only Claude chiefs ran before the harness was recorded.
        for name, f, text in (("old-json", "chief.json", '{"pid": 1, "start": "then"}'), ("old-lock", "chief.lock", ""),
                              ("old-tasks", "events.jsonl", "")):
            subprocess.run(["git", "init", "-q", self.root / name], check=True)
            (state / f"cos-{name}").mkdir(parents=True)
            (state / f"cos-{name}" / f).write_text(text)
            self.assertEqual(chief(name, "--harness", "agy")[1], state.resolve() / f"cos-{name}.agy", name)

    def test_an_unknown_harness_is_refused(self):
        for args in (["--harness", "gemini"], ["--harness"]):
            result = self.cli("chief", *args)
            self.assertEqual(result.returncode, 2, args)
            self.assertIn("--harness takes claude, codex or agy", result.stderr)

    def script(self, name, source):
        path = self.bin / name
        path.write_text(source)
        path.chmod(0o755)

    def stop(self, proc):
        if proc.poll() is None:
            proc.kill()
        proc.communicate(timeout=5)

    def wait_for(self, check):
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            if check():
                return
            time.sleep(0.03)
        self.fail("timed out waiting for process state")

    def cli(self, *args, env=None):
        return subprocess.run([*CLI, *args], env=self.env if env is None else env,
                              cwd=self.root, capture_output=True, text=True, timeout=30)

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
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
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
        env["COS_PROFILE"] = env["COS_TERMS"] = "inherited"
        result = subprocess.run([*CLI, "chief", "--report", "--resume", "a b"],
                                env=env, cwd=repo / "child", capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        args, ledger, actor, role, profile, launched = json.loads(result.stdout.splitlines()[-1])
        self.assertEqual(args[:9], ["--model", "opus", "--effort", "xhigh", "--name", "cos-myrepo", "--report",
                                 "--resume", "a b"])
        prompt = args[args.index("--append-system-prompt") + 1]
        self.assertIn("# Chief of staff", prompt)
        # The asker asks the human: the chief cannot open a dialog that would hold its turn.
        self.assertIn("--disallowedTools=AskUserQuestion", args)
        # The terms cos terms renders, and their digest, which its hook compares on a restart or compaction.
        self.assertEqual((prompt, launched), (terms.chief("claude-code"), terms.digest(prompt)))
        self.assertEqual(Path(ledger), self.root.resolve() / "state/cos/cos-myrepo")
        self.assertEqual(actor, "driver")
        self.assertEqual((role, profile), ("chief", None))

    def repo(self, name, remote=None):
        repo = self.root / name
        subprocess.run(["git", "init", "-q", repo], check=True)
        if remote:
            subprocess.run(["git", "-C", repo, "remote", "add", "origin", remote], check=True)
        return repo

    def test_a_claude_chiefs_memory_is_its_repos_folder_by_origin_else_by_ledger_name(self):
        state = self.root / "state"
        for i, (remote, key) in enumerate((("git@github.com:o/r.git", "o-r"), ("https://github.com/o/r", "o-r"),
                                           ("ssh://git@github.com:22/o/r.git/", "o-r"), (None, "cos-plain"))):
            with self.subTest(remote):
                repo = self.repo(f"r{i}" if remote else "plain", remote)
                done = subprocess.run([*CLI, "chief", "--report"], env=dict(self.env, COS_STATE=str(state)), cwd=repo,
                                      capture_output=True, text=True, timeout=30)
                args = self.launched(done)
                folder = state.resolve() / "memory" / key
                self.assertEqual(json.loads(args[args.index("--settings") + 1])["autoMemoryDirectory"], str(folder))
                self.assertTrue(folder.is_dir())

    def test_a_chief_in_a_worktree_of_a_repo_with_no_origin_shares_the_main_checkouts_memory(self):
        # Its leads read memory/cos-<main checkout dir> (terms.py), so the chief writes there too.
        state, repo = self.root / "state", self.repo("main")
        git = ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-C", repo]
        subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "init"], check=True)
        subprocess.run([*git, "worktree", "add", "-q", "-b", "side", self.root / "side"], check=True)
        done = subprocess.run([*CLI, "chief", "--report"], env=dict(self.env, COS_STATE=str(state)),
                              cwd=self.root / "side", capture_output=True, text=True, timeout=8)
        args = self.launched(done)
        folder = state.resolve() / "memory" / "cos-main"
        self.assertEqual(json.loads(args[args.index("--settings") + 1])["autoMemoryDirectory"], str(folder))

    def test_a_chief_whose_memory_folder_cannot_be_made_starts_without_it(self):
        state = self.root / "state-file"
        state.write_text("not a folder")
        done = subprocess.run([*CLI, "chief", "--report"], env=dict(self.env, COS_STATE=str(state)),
                              cwd=self.repo("nomem", None), capture_output=True, text=True, timeout=30)
        self.assertIn("cos chief: warning: no shared memory folder: ", done.stderr)
        args = self.launched(done)
        self.assertNotIn("autoMemoryDirectory", json.loads(args[args.index("--settings") + 1]))

    def test_a_codex_or_agy_chief_is_told_the_shared_memory_folder_and_its_index(self):
        self.stub_agy()
        self.script("codex", f"#!{sys.executable}\nimport json, sys\nprint(json.dumps([sys.argv[1:]]))\n")
        repo = self.repo("repo", "git@github.com:o/r.git")
        state = self.root / "state"
        folder = state.resolve() / "memory" / "o-r"

        def terms(harness):
            done = subprocess.run([*CLI, "chief", "--harness", harness, "--report"], env=dict(self.env, COS_STATE=str(state)),
                                  cwd=repo, capture_output=True, text=True, timeout=30)
            args = self.launched(done)
            if harness == "agy":
                return self.agy_files()[0]
            config = dict(args[i + 1].split("=", 1) for i, a in enumerate(args[:-1]) if a == "-c")
            return json.loads(config["developer_instructions"])

        for harness in ("codex", "agy"):
            with self.subTest(harness):
                (folder / "MEMORY.md").unlink(missing_ok=True)
                text = terms(harness)
                self.assertIn(str(folder), text)
                self.assertIn("MEMORY.md is empty", text)
                (folder / "MEMORY.md").write_text("- [Fact](fact.md) — the hook\n")
                text = terms(harness)
                self.assertIn("- [Fact](fact.md) — the hook", text)
                self.assertNotIn("MEMORY.md is empty", text)

    def stub_reason(self, live_convs=()):
        """Reason's `who` lists each conversation in live_convs online."""
        self.script("reason", f"""#!{sys.executable}
import json, os
me = os.environ.get("CLAUDE_CODE_SESSION_ID")
print(json.dumps({{"sessions": [{{"is_me": True, "status": "online", "address": "me/" + me + "@mini", "since": 1}}]
                  if me in {list(live_convs)!r} else []}}))
""")
        self.env["REASON_NETWORK"] = str(self.bin / "reason")

    def ps_start(self, pid):
        return subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True,
                              env=dict(os.environ, TZ="UTC", LC_ALL="C")).stdout.strip()

    def record(self, live=True, conv="old-chief", transcript=True, **more):
        """A chief record: live names this test's own process with its start time, dead the same pid with another;
        transcript: its Claude Code transcript exists under its config, as once the chief took a turn."""
        (self.root / "ledger").mkdir(exist_ok=True)
        if transcript and conv:
            (Path(more.get("config") or self.root / "config") / "projects" / "p").mkdir(parents=True, exist_ok=True)
            (Path(more.get("config") or self.root / "config") / "projects" / "p" / f"{conv}.jsonl").write_text("{}\n")
        rec = {"procs": [{"pid": os.getpid(),
                          "start": self.ps_start(os.getpid()) if live else "Mon Jan  1 00:00:00 2001"}],
               "conv": conv, "pane": "block:old", "session": "session:chief", "cwd": str(self.root),
               "config": str(self.root / "config"), "args": [], **more}
        (self.root / "ledger" / "chief.json").write_text(json.dumps(rec))

    def recorded(self):
        return json.loads((self.root / "ledger" / "chief.json").read_text())

    def reported(self):
        """The environment the stub claude ran with, as --report wrote it."""
        return json.loads((self.root / "env.json").read_text())

    def launched(self, result):
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout.splitlines()[-1])[0]

    def test_a_new_chief_gets_a_session_id_and_is_recorded(self):
        result = self.cli("chief", "--report")
        args = self.launched(result)
        # cos's hook on every event it reads, the tool events on Bash only: the asker, not the chief, asks the human.
        # And cos terms on SessionStart, which points it at changed terms after a restart or compaction. PreCompact's
        # hook steers the compaction summary.
        hook = {"type": "command", "command": "cos claim-hook --harness claude-code || true"}
        reload = {"type": "command", "command": "cos terms --hook || true", "timeout": 30}
        self.assertEqual(json.loads(args[args.index("--settings") + 1])["hooks"], {
            **{e: [{"matcher": "Bash", "hooks": [hook]}] for e in ("PreToolUse", "PostToolUse")},
            **{e: [{"hooks": [hook]}] for e in ("UserPromptSubmit", "Stop", "SessionEnd", "PreCompact")},
            "SessionStart": [{"hooks": [hook]}, {"hooks": [reload]}]})
        rec = self.recorded()
        self.assertEqual(rec["conv"], args[args.index("--session-id") + 1])
        self.assertEqual(rec["args"], args[args.index("--name") + 2:args.index("--settings")], "its own flags")
        self.assertEqual((rec["pane"], rec["session"], rec["cwd"], rec["previous"]),
                         ("block:first", "session:chief-tests", os.path.realpath(self.root), None))
        self.assertTrue(rec["procs"][0]["start"])
        self.assertNotIn("asks", rec)

    def test_a_second_chief_is_refused_while_the_first_runs_and_starts_once_it_exits(self):
        self.stub_reason(live_convs=["held"])
        first = self.start("chief", "--hold", "--session-id", "held")
        self.wait_for(lambda: self.chief_ready() or first.poll() is not None)
        self.assertIsNone(first.poll())
        self.assertEqual([p["pid"] for p in self.recorded()["procs"]], [first.pid])
        second = self.cli("chief", "--report", env=dict(self.env, REX_BLOCK="block:second", TZ="Asia/Tokyo"))
        self.assertEqual((second.returncode, second.stdout), (1, ""))
        for want in ("already has a live chief", f"pid {first.pid}", "conversation held", "me/held@mini",
                     "Rex session session:chief-tests, pane block:first", "claude --resume held",
                     f"LEDGER_DIR={shlex.quote(os.path.realpath(self.root / 'ledger'))} cos chief --resume held"):
            self.assertIn(want, second.stderr)
        first.communicate("\n", timeout=5)
        third = self.cli("chief", "--report", "--fresh", env=dict(self.env, REX_BLOCK="block:second"))
        self.launched(third)
        self.assertIn("cos chief --resume held", third.stderr)
        self.assertEqual((self.recorded()["pane"], self.recorded()["previous"]), ("block:second", "held"))

    def test_the_refusal_names_the_conversation_after_clear(self):
        self.record()
        self.session_record("cleared")
        result = self.cli("chief", "--report")
        self.assertEqual(result.returncode, 1)
        self.assertIn("conversation cleared", result.stderr)
        self.assertIn(f"CLAUDE_CONFIG_DIR={shlex.quote(str(self.root / 'config'))} claude --resume cleared",
                      result.stderr)
        self.assertEqual(self.recorded()["conv"], "cleared")
        self.assertEqual(self.cli("chief", "--report", "--resume", "old-chief").returncode, 1)
        self.launched(self.cli("chief", "--report", "--resume", "cleared"))

    def test_a_program_in_the_old_pane_does_not_block(self):
        self.script("rex", "#!/bin/sh\necho '{\"foreground\": {\"name\": \"vim\"}}'\n")
        self.record(live=False)
        result = self.cli("chief", "--report", "--fresh")
        self.launched(result)
        self.assertIn("cos chief --resume old-chief", result.stderr)

    def test_a_pid_recorded_with_no_start_that_runs_another_conversation_is_never_taken_for_the_chief(self):
        self.record(procs=[{"pid": os.getppid(), "start": "", "pane": "block:other"},  # its cos chief's ps failed
                           {"pid": os.getpid(), "start": self.ps_start(os.getpid()), "pane": "block:chief"}])
        self.session_record("unrelated", pid=os.getppid())  # that pid runs another Claude Code conversation now
        self.session_record("old-chief")
        result = self.cli("chief", "--report")
        self.assertEqual(result.returncode, 1)
        self.assertIn("conversation old-chief", result.stderr)
        self.assertEqual(self.recorded()["conv"], "old-chief")
        self.assertEqual(self.cli("chief", "--report", "--resume", "unrelated").returncode, 1, "no join of it")
        self.side_tab({"block:other": {"label": "other", "fg": "claude"}})
        result = self.cli("side", "--open")
        self.assertEqual(result.returncode, 0, result.stderr)
        split, = self.rex_calls("split")
        self.assertEqual(split[split.index("-b") + 1], "block:chief")

    def test_unreadable_liveness_warns_and_starts(self):
        self.record()
        self.script("ps", "#!/bin/sh\nexit 2\n")
        result = self.cli("chief", "--report")
        self.launched(result)
        self.assertIn("warning: cannot read", result.stderr)
        self.assertNotIn("COS_CHIEF_FORCE", result.stderr)
        self.assertEqual(self.recorded()["procs"][0]["pid"], os.getpid())

    def session_record(self, conv, pid=None):
        (self.root / "config" / "sessions").mkdir(parents=True, exist_ok=True)
        (self.root / "config" / "sessions" / f"{pid or os.getpid()}.json").write_text(json.dumps({"sessionId": conv}))

    def test_resuming_the_ledgers_chief_is_allowed_and_keeps_a_live_record(self):
        self.record()
        self.session_record("old-chief")
        args = self.launched(self.cli("chief", "--report", "--resume", "old-chief"))
        self.assertNotIn("--session-id", args)
        self.assertEqual(self.recorded()["pane"], "block:old")
        self.assertEqual(len(self.recorded()["procs"]), 2)

    def test_a_second_process_of_the_chiefs_conversation_keeps_the_ledger_after_the_first_exits(self):
        first = self.start("chief", "--hold", "--session-id", "held")
        self.wait_for(lambda: self.chief_ready() or first.poll() is not None)
        (self.root / "ledger" / "ready").unlink()
        second = self.start("chief", "--hold", "--resume", "held")
        self.wait_for(lambda: self.chief_ready() or second.poll() is not None)
        self.assertIsNone(second.poll())
        first.communicate("\n", timeout=5)
        self.assertEqual(self.cli("chief", "--report").returncode, 1)
        second.communicate("\n", timeout=5)
        self.launched(self.cli("chief", "--report"))

    def test_a_chief_from_cos_0_9_0_holding_chief_lock_refuses(self):
        import fcntl
        (self.root / "ledger").mkdir()
        lease = open(self.root / "ledger" / "chief.lock", "a+")
        self.addCleanup(lease.close)
        lease.write('{"pid": 7, "block": "block:legacy", "token": "secret"}')
        lease.flush()
        fcntl.flock(lease, fcntl.LOCK_EX)
        result = self.cli("chief", "--report")
        self.assertEqual(result.returncode, 1)
        self.assertIn("block:legacy", result.stderr)
        self.assertNotIn("secret", result.stderr)
        fcntl.flock(lease, fcntl.LOCK_UN)
        self.launched(self.cli("chief", "--report"))

    def test_resuming_an_exited_chief_records_it(self):
        self.record(live=False)
        self.launched(self.cli("chief", "--report", "--resume", "old-chief"))
        self.assertEqual((self.recorded()["conv"], self.recorded()["pane"], self.recorded()["previous"]),
                         ("old-chief", "block:first", None))

    def ended(self, conv, kind="claude-code", ledger=None):
        """The clean-exit mark the chief's own SessionEnd hook leaves, under the LEDGER_DIR it runs with."""
        from cos.bin import claim
        with mock.patch.dict(os.environ, {"LEDGER_DIR": str(ledger or self.root / "ledger")}):
            mark = claim.end_mark(f"{kind}:{conv}")
        mark.parent.mkdir(parents=True, exist_ok=True)
        mark.write_text("prompt_input_exit")

    def test_a_chief_that_exited_uncleanly_is_resumed(self):
        self.record(live=False)
        result = self.cli("chief", "--report")
        args = self.launched(result)
        self.assertEqual(args[args.index("--resume"):args.index("--resume") + 2], ["--resume", "old-chief"])
        self.assertNotIn("--session-id", args)
        self.assertIn("last chief (old-chief) has exited; resuming it. `cos chief --fresh` starts a new "
                      "conversation.", result.stderr)
        self.assertNotIn("Starting a new chief", result.stderr)
        self.assertEqual((self.recorded()["conv"], self.recorded()["pane"]), ("old-chief", "block:first"))

    def test_a_chief_that_died_before_its_first_turn_starts_a_new_conversation(self):
        self.record(live=False, transcript=False)
        args = self.launched(self.cli("chief", "--report"))
        self.assertNotIn("--resume", args)
        self.assertEqual(self.recorded()["previous"], "old-chief")

    def test_a_chief_that_exited_cleanly_is_resumed_too(self):
        self.record(live=False)
        self.ended("old-chief")
        result = self.cli("chief", "--report")
        args = self.launched(result)
        self.assertEqual(args[args.index("--resume"):args.index("--resume") + 2], ["--resume", "old-chief"])
        self.assertNotIn("Starting a new chief", result.stderr)

    def test_fresh_starts_a_new_conversation_and_is_not_passed_on(self):
        self.record(live=False)
        args = self.launched(self.cli("chief", "--report", "--fresh"))
        self.assertNotIn("--resume", args)
        self.assertNotIn("--fresh", args)
        rec = self.recorded()
        self.assertEqual((rec["conv"], rec["previous"]), (args[args.index("--session-id") + 1], "old-chief"))
        self.assertNotIn("--fresh", rec["args"])

    def test_a_conversation_named_in_the_args_is_the_one_started_after_an_unclean_exit(self):
        for given, conv in ((["--resume", "other"], "other"), (["-r", "other"], "other"),
                            (["--resume=other"], "other"), (["--session-id", "mine"], "mine"), (["--continue"], None)):
            with self.subTest(given):
                self.record(live=False)
                args = self.launched(self.cli("chief", "--report", *given))
                self.assertNotIn("old-chief", args)
                self.assertEqual(self.recorded()["conv"], conv)

    def test_a_codex_chief_that_exited_is_resumed_with_codex_resume(self):
        self.script("codex", f"#!{sys.executable}\nimport json, sys\nprint(json.dumps([sys.argv[1:]]))\n")
        self.record(live=False, conv="t-1", harness="codex", config=None)
        self.ended("t-1", kind="codex")
        args = self.launched(self.cli("chief", "--harness", "codex", "--report"))
        self.assertEqual(args[:2], ["resume", "t-1"])

    def test_an_agy_chief_that_exited_is_never_resumed_by_cos_chief(self):
        self.stub_agy()
        self.record(live=False, conv="g-1", harness="agy", config=None)
        result = self.cli("chief", "--harness", "agy", "--report")
        self.assertNotIn("g-1", self.launched(result))
        self.assertIn("Starting a new chief", result.stderr)

    def test_a_record_from_before_cos_kept_its_flags_is_resumed(self):
        self.record(live=False)
        rec = self.recorded()
        del rec["args"]
        (self.root / "ledger" / "chief.json").write_text(json.dumps(rec))
        self.assertIn("old-chief", self.launched(self.cli("chief", "--report")))

    def test_an_unclean_exit_resumes_on_the_claude_account_it_ran_on(self):
        work = self.root / "work"
        self.record(live=False, config=str(work))
        result = self.cli("chief", "--report")
        self.assertIn("--resume", self.launched(result))
        self.assertIn(f"resuming it on its Claude account {work}.", result.stderr)
        self.assertEqual((self.reported()["CLAUDE_CONFIG_DIR"], self.recorded()["config"]), (str(work), str(work)))
        # Its asker runs on that account too, not on the caller's.
        self.assertIn(f"CLAUDE_CONFIG_DIR={work}", self.splits()[-1])
        # The default account runs with no CLAUDE_CONFIG_DIR, as a chief started there did.
        default = self.root / "home" / ".claude"
        self.record(live=False, config=str(default))
        self.assertIn("--resume", self.launched(self.cli("chief", "--report")))
        self.assertEqual((self.reported()["CLAUDE_CONFIG_DIR"], self.recorded()["config"]), (None, None))

    def test_a_default_account_chief_records_and_exports_no_config_dir(self):
        # CLAUDE_CONFIG_DIR=~/.claude is not the default: claude then keeps its state in ~/.claude/.claude.json, not
        # ~/.claude.json, and loses the user's MCP servers.
        default = str(self.root / "home" / ".claude")
        for given in (None, default):
            with self.subTest(given):
                (self.root / "ledger" / "chief.json").unlink(missing_ok=True)
                env = {k: v for k, v in self.env.items() if k != "CLAUDE_CONFIG_DIR"}
                self.launched(self.cli("chief", "--report", "--fresh",
                                       env=env if given is None else dict(env, CLAUDE_CONFIG_DIR=given)))
                self.assertIsNone(self.recorded()["config"])
        # A record from before this fix holds the default's path: its reopen lines export nothing either.
        self.record(config=default)
        refused = self.cli("chief", "--report")
        self.assertIn("cos chief --resume old-chief", refused.stderr)
        self.assertNotIn("CLAUDE_CONFIG_DIR=", refused.stderr)

    def test_cos_serves_reopen_never_joins_a_chief_that_came_back(self):
        # COS_CHIEF_REVIVE=1 marks cos revive --auto's reopen, which saw the chief dead a moment before.
        self.record()
        self.session_record("old-chief")
        before = (self.root / "ledger" / "chief.json").read_text()
        revive = dict(self.env, COS_CHIEF_REVIVE="1")
        result = self.cli("chief", "--report", "--resume", "old-chief", env=revive)
        self.assertEqual((result.returncode, result.stdout), (1, ""))
        self.assertIn("ledger's chief is live again", result.stderr)
        self.assertEqual((self.root / "ledger" / "chief.json").read_text(), before)
        self.record(live=False)
        self.launched(self.cli("chief", "--report", "--resume", "old-chief", env=revive))
        self.assertIsNone(self.reported()["COS_CHIEF_REVIVE"])

    def test_a_reopen_prompt_from_the_environment_goes_last_to_claude_and_never_into_the_record(self):
        self.record(live=False)
        env = dict(self.env, COS_CHIEF_PROMPT="cos: read the inbox")
        args = self.launched(self.cli("chief", "--report", "--model", "opus", "--resume", "old-chief", env=env))
        self.assertEqual(args[-1], "cos: read the inbox")
        self.assertEqual(self.recorded()["args"], ["--report", "--model", "opus", "--resume", "old-chief"])
        self.assertIsNone(self.reported()["COS_CHIEF_PROMPT"])

    def test_anything_else_is_refused_while_the_chief_runs(self):
        self.record()
        self.session_record("old-chief")
        for args in (["--resume", "other"], ["-r", "other"], ["--resume=other"], ["--continue"], ["--resume"],
                     ["--name", "-p"], [], ["-p", "hi"], ["--resume", "old-chief", "--resume", "other"], ["--resume", "old-chief", "-rother"]):
            self.assertEqual(self.cli("chief", "--report", *args).returncode, 1, args)

    def test_print_and_help_first_neither_check_nor_record(self):
        self.record()
        for args in (["--help"], ["-v"]):
            self.assertNotIn("--session-id", self.launched(self.cli("chief", *args, "--report")))
        self.assertEqual(self.recorded()["conv"], "old-chief")

    def test_continue_after_an_exited_chief_starts_unnamed(self):
        self.record(live=False)
        self.launched(self.cli("chief", "--report", "--continue"))
        self.assertEqual((self.recorded()["conv"], self.recorded()["previous"]), (None, "old-chief"))

    def test_a_failed_launch_restores_the_record(self):
        self.record(live=False)
        before = (self.root / "ledger" / "chief.json").read_text()
        env = dict(self.env, PATH=f"{self.root / 'empty'}:/usr/bin:/bin")
        result = self.cli("chief", "--report", "--resume", "typo", env=env)
        self.assertEqual(result.returncode, 1)
        self.assertEqual((self.root / "ledger" / "chief.json").read_text(), before)

    def test_a_malformed_record_does_not_block(self):
        (self.root / "ledger").mkdir()
        (self.root / "ledger" / "chief.json").write_text('{"procs": [{"pid": "1", "start": 2}]}')
        self.launched(self.cli("chief", "--report"))

    def test_a_prompt_after_double_dash_is_not_read_as_options(self):
        args = self.launched(self.cli("chief", "--report", "--", "--resume old"))
        # claude reads no option after `--`: every one cos gives comes before it, and the prompt stays last.
        end = args.index("--")
        for option in ("--session-id", "--settings", "--append-system-prompt", "--dangerously-skip-permissions",
                       "--disallowedTools=AskUserQuestion"):
            self.assertLess(args.index(option), end, option)
        self.assertEqual(args[end:], ["--", "--resume old"])
        conv = args[args.index("--session-id") + 1]
        self.assertEqual((self.recorded()["conv"], self.recorded()["args"]),
                         (conv, ["--session-id", conv, "--report", "--", "--resume old"]))

    def test_forking_the_chief_gets_its_own_session_id(self):
        args = self.launched(self.cli("chief", "--report", "--resume", "old", "--fork-session"))
        self.assertEqual(self.recorded()["conv"], args[args.index("--session-id") + 1])

    def test_the_override_starts_a_second_chief_that_holds_the_ledger_too(self):
        self.record()
        args = self.launched(self.cli("chief", "--report", env=dict(self.env, COS_CHIEF_FORCE="1")))
        self.assertIn("--session-id", args)
        self.assertEqual(self.recorded()["conv"], "old-chief")
        self.assertEqual(len(self.recorded()["procs"]), 2)

    def test_a_search_term_resume_does_not_join_without_claudes_record(self):
        self.record(conv="some words")
        self.assertEqual(self.cli("chief", "--report", "--resume", "some words").returncode, 1)

    def test_background_launches_are_refused(self):
        for flag in ("--bg", "--background"):
            result = self.cli("chief", "--report", flag)
            self.assertEqual(result.returncode, 1)
            self.assertIn("foreground", result.stderr)
        # After `--` it is the prompt's text.
        args = self.launched(self.cli("chief", "--report", "--", "--background"))
        self.assertEqual(args[args.index("--"):], ["--", "--background"])
