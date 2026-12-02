"""The harness contract: what a chief and a lead must get on each harness cos supports, run over identities.HARNESSES
against stub CLIs and the hook payloads each harness really sent (tests/fixtures/hooks/<kind>/)."""
import contextlib
import http.server
import io
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "cos" / "bin"))
sys.path.insert(0, str(ROOT))
import doorbell  # noqa: E402
import identities  # noqa: E402
from cos import chief  # noqa: E402
from cos.ledger import cli as ledger_cli  # noqa: E402

CLI = [sys.executable, "-m", "cos.cli"]
FIXTURES = ROOT / "tests" / "fixtures" / "hooks"
IDENTITY = ("CLAUDECODE", "CLAUDE_CODE_SESSION_ID", "CODEX_THREAD_ID", "ANTIGRAVITY_CONVERSATION_ID",
            "REASON_NETWORK_AGENT", "REASON_NETWORK_SESSION")
ROLE = ("LEDGER_DIR", "LEDGER_AS", "COS_ROLE")
# The events whose hooks cos itself passes to a chief, per harness: all it reads, but agy has no SessionEnd and no
# UserPromptSubmit, whose part its PreInvocation plays.
CHIEF_EVENTS = {"claude-code": {"SessionStart", "UserPromptSubmit", "PreToolUse", "PostToolUse", "Stop", "SessionEnd",
                                "PermissionRequest"},
                "codex": {"SessionStart", "UserPromptSubmit", "PreToolUse", "PostToolUse", "Stop", "SessionEnd"},
                "antigravity": {"SessionStart", "PreInvocation", "PreToolUse", "PostToolUse", "Stop"}}
# The event each harness sends per human prompt, and its turn key there (tests/fixtures/hooks/<kind>/<event>.json).
PROMPT_EVENT = {"claude-code": ("UserPromptSubmit", "7af6f4bb-d933-4fbe-9518-e9396271c6cf"),
                "codex": ("UserPromptSubmit", "01a23266-3f88-7a61-bf45-3a1f19fe4782"),
                "antigravity": ("PreInvocation", "1")}
# Words that name one harness's tool, path or variable: cos.md and lead.md leave them to the per-harness preface.
HARNESS_WORDS = re.compile(r"\bClaude\b|\bCodex\b|\bAntigravity\b|\bagy\b|~/\.(?:claude|codex|gemini)\b"
                           r"|CLAUDE_CODE_SESSION_ID|CODEX_THREAD_ID|ANTIGRAVITY_CONVERSATION_ID"
                           r"|run_in_background|\bAgent tool\b|call_mcp_tool|\brun_command\b|\bBash\b")
GATED = "gh pr merge 7 --squash"


class Ingress(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("content-length") or 0))
        self.server.log.append({"path": self.path, "body": json.loads(body or b"null")})
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps(self.server.replies.get(self.path, {"status": "Accepted"})).encode())

    def log_message(self, *args):
        pass


class Contract(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="cos harness ")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.home = self.root / "home"
        self.home.mkdir()
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Ingress)
        self.server.log, self.server.replies = [], {}
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        url = f"http://127.0.0.1:{self.server.server_address[1]}"
        state = self.root / "state"
        state.mkdir()
        (state / "machine.json").write_text(json.dumps({"person": "m-person"}))
        self.env = {k: v for k, v in os.environ.items() if k not in (*IDENTITY, *ROLE, "COS_CHIEF_FORCE")}
        self.env.update(PATH=f"{self.bin}:{os.environ['PATH']}", PYTHONPATH=str(ROOT), HOME=str(self.home),
                        COS_RESTATE_INGRESS=url, COS_RESTATE_ADMIN=url, COS_STATE=str(state), REX_BLOCK="",
                        REASON_NETWORK=str(self.bin / "reason-network"), GIT_CONFIG_GLOBAL="/dev/null",
                        GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
                        GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
        self.env.pop("CLAUDE_CONFIG_DIR", None)
        self.env.pop("CODEX_HOME", None)
        self.script("reason-network", "#!/bin/sh\nexit 0\n")
        self.script("ledger", f'#!/bin/sh\nexec {sys.executable} -c "import sys; sys.path.insert(0, {str(ROOT)!r}); '
                              f'from cos.ledger.cli import main; sys.exit(main())" "$@"\n')

    def script(self, name, text):
        path = self.bin / name
        path.write_text(text)
        path.chmod(0o755)

    def kinds(self):
        return list(identities.HARNESSES)

    # Launch

    def launch(self, kind, extra=()):
        """cos chief --harness <cli> run against a stub of that CLI, from a shell that carries another session's
        identity: (the stub's argv, its env, the ledger)."""
        cli = identities.HARNESSES[kind]["cli"]
        report = self.root / f"{cli}.json"
        self.script(cli, f"#!{sys.executable}\nimport json, os, sys\n"
                         f"open({str(report)!r}, 'w').write(json.dumps([sys.argv[1:], dict(os.environ)]))\n")
        ledger = self.root / f"ledger-{cli}"
        env = dict(self.env, LEDGER_DIR=str(ledger), CLAUDECODE="1", CLAUDE_CODE_SESSION_ID="outer",
                   CODEX_THREAD_ID="outer", ANTIGRAVITY_CONVERSATION_ID="outer", REASON_NETWORK_AGENT="x",
                   REASON_NETWORK_SESSION="outer")
        done = subprocess.run([*CLI, "chief", "--harness", cli, *extra], cwd=self.root, env=env, capture_output=True,
                              text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        argv, got = json.loads(report.read_text())
        return argv, got, ledger.resolve()

    def value(self, argv, flag):
        return [argv[i + 1] for i, a in enumerate(argv[:-1]) if a == flag]

    def codex_config(self, argv):
        return dict(a.split("=", 1) for a in self.value(argv, "-c"))

    def terms(self, kind, argv, ledger):
        if kind == "claude-code":
            return "\n".join(self.value(argv, "--append-system-prompt"))
        if kind == "codex":
            return json.loads(self.codex_config(argv)["developer_instructions"])
        return (ledger / "agy" / ".agents" / "agents" / "cos-chief.md").read_text()

    def hooks(self, kind, argv, ledger):
        """{event: [the commands cos passed for it]}."""
        if kind == "claude-code":
            given = json.loads(self.value(argv, "--settings")[-1]).get("hooks") or {}
        elif kind == "codex":
            given = {k[len("hooks."):]: self.toml_hooks(v) for k, v in self.codex_config(argv).items()
                     if k.startswith("hooks.")}
        else:
            plugin = ledger / "agy" / ".agents" / "plugins" / "cos-chief" / "hooks.json"
            given = json.loads(plugin.read_text())["cos"]
        return {e: [h["command"] for g in groups for h in g.get("hooks", [g])] for e, groups in given.items()}

    def toml_hooks(self, value):
        # The inline TOML cos writes: [{matcher="*",hooks=[{type="command",command="...",timeout=10}]}].
        return [{"hooks": [{"command": json.loads(c)} for c in re.findall(r'command=("(?:[^"\\]|\\.)*")', value)]}]

    def test_a_chief_gets_its_terms_and_preface_in_its_harness_form(self):
        for kind in self.kinds():
            with self.subTest(kind):
                argv, _, ledger = self.launch(kind)
                terms = self.terms(kind, argv, ledger)
                self.assertIn("# Chief of staff", terms)
                preface = (ROOT / "cos" / "agents" / "harness" / f"{kind}.md").read_text().strip()
                self.assertIn(preface, terms)
                self.assertLess(terms.index(preface), terms.index("# Chief of staff"))

    def test_a_chief_runs_at_the_highest_effort_and_low_verbosity_set_per_session(self):
        for kind in self.kinds():
            with self.subTest(kind):
                argv, _, ledger = self.launch(kind)
                if kind == "claude-code":
                    self.assertEqual(self.value(argv, "--effort"), ["xhigh"])
                    self.assertEqual(json.loads(self.value(argv, "--settings")[-1])["outputStyle"], "Concise")
                elif kind == "codex":
                    config = self.codex_config(argv)
                    self.assertEqual((config["model_reasoning_effort"], config["model_verbosity"]),
                                     ('"xhigh"', '"low"'))
                    self.assertEqual(self.value(argv, "-m"), ["gpt-6.2-astra"])
                else:
                    self.assertEqual(self.value(argv, "--model"), ["gemini-4-neon-xhigh"])
                    self.assertEqual(json.loads(self.value(argv, "--settings")[-1])["verbosity"], "low")
                self.assertEqual(sorted(p.name for p in self.home.iterdir()), [],
                                 "a launch writes nothing under HOME (.claude, .codex, .gemini)")

    def test_a_chief_skips_permission_prompts(self):
        flag = {"claude-code": "--dangerously-skip-permissions", "codex": "--dangerously-bypass-approvals-and-sandbox",
                "antigravity": "--dangerously-skip-permissions"}
        for kind in self.kinds():
            with self.subTest(kind):
                argv, _, _ = self.launch(kind)
                self.assertIn(flag[kind], argv)
                if kind == "codex":
                    # Trusted for this session only: no trust dialog, nothing written to ~/.codex/config.toml.
                    self.assertEqual(self.codex_config(argv)["projects"], f'{{"{self.root}"={{trust_level="trusted"}}}}')

    def test_a_chief_runs_cos_claim_hook_for_its_harness_on_every_event_cos_passes(self):
        for kind in self.kinds():
            with self.subTest(kind):
                argv, env, ledger = self.launch(kind)
                hooks = self.hooks(kind, argv, ledger)
                self.assertEqual(set(hooks), CHIEF_EVENTS[kind])
                # Codex's hook shell is zsh, whose startup files may reorder PATH: its hook names the launch's.
                pin = f"PATH={shlex.quote(env['PATH'])} " if kind == "codex" else ""
                command = f"{pin}cos claim-hook --harness {kind} || true"
                want = {e: [command] for e in CHIEF_EVENTS[kind]}
                # A Claude Code chief's terms reload: /restart and /compact keep the terms it launched with.
                if kind == "claude-code":
                    want["SessionStart"].append("cos terms --hook || true")
                self.assertEqual(hooks, want)
                if kind == "codex":
                    self.assertIn("--dangerously-bypass-hook-trust", argv)

    def test_a_codex_hook_runs_the_cos_on_its_chiefs_path_whatever_the_shell_startup_files_put_first(self):
        # Codex runs a hook with zsh -c, which reads ~/.zshenv first (measured, codex-cli 0.172.0); bash -c reads
        # BASH_ENV the same way, so this runs where zsh is missing too.
        argv, env, ledger = self.launch("codex")
        command = self.hooks("codex", argv, ledger)["Stop"][0]
        self.script("cos", "#!/bin/sh\necho launched\n")
        decoy = self.root / "decoy"
        decoy.mkdir()
        (decoy / "cos").write_text("#!/bin/sh\necho decoy\n")
        (decoy / "cos").chmod(0o755)
        startup = self.root / "zdotdir"
        startup.mkdir()
        (startup / ".zshenv").write_text(f"export PATH={shlex.quote(str(decoy))}:$PATH\n")
        shells = [("bash", {"BASH_ENV": str(startup / ".zshenv")})] + \
            ([("zsh", {"ZDOTDIR": str(startup)})] if shutil.which("zsh") else [])
        for shell, startup_env in shells:
            with self.subTest(shell):
                done = subprocess.run([shell, "-c", command], env=dict(env, **startup_env), input="",
                                      capture_output=True, text=True, timeout=30)
                self.assertEqual(done.stdout, "launched\n", done.stderr)

    def test_a_chief_drops_the_identity_it_inherited_and_its_tool_shells_see_the_ledger(self):
        for kind in self.kinds():
            with self.subTest(kind):
                argv, env, ledger = self.launch(kind)
                self.assertEqual({k: env.get(k) for k in IDENTITY}, dict.fromkeys(IDENTITY))
                want = {"LEDGER_DIR": str(ledger), "LEDGER_AS": "driver", "COS_ROLE": "chief"}
                self.assertEqual({k: env.get(k) for k in ROLE}, want)
                if kind == "codex":
                    # Codex hands its tool shells only the core variables under inherit = "core".
                    config = self.codex_config(argv)
                    self.assertEqual({k: json.loads(config[f"shell_environment_policy.set.{k}"]) for k in ROLE}, want)

    def test_a_codex_chief_keeps_the_callers_model_and_flags_and_resumes_as_codex_does(self):
        # codex refuses an option given twice, and resumes with a subcommand, a bare one opening its picker.
        for extra, head, model in ((["-m", "gpt-x"], [], ["-m", "gpt-x"]),
                                   (["--resume", "t-1"], ["resume", "t-1"], ["-m", "gpt-6.2-astra"]),
                                   (["--resume=t-2"], ["resume", "t-2"], ["-m", "gpt-6.2-astra"]),
                                   (["--resume"], ["resume"], ["-m", "gpt-6.2-astra"])):
            with self.subTest(extra):
                argv, _, _ = self.launch("codex", extra)
                self.assertEqual(argv[:len(head)], head)
                self.assertEqual([a for i, a in enumerate(argv) if a in ("-m", "--resume")
                                  or i and argv[i - 1] == "-m"], model)
                self.assertEqual(argv.count("--dangerously-bypass-approvals-and-sandbox"), 1)
        argv, _, _ = self.launch("codex", ["--dangerously-bypass-approvals-and-sandbox"])
        self.assertEqual(argv.count("--dangerously-bypass-approvals-and-sandbox"), 1)

    def test_a_chief_is_recorded_with_its_harness(self):
        for kind in self.kinds():
            with self.subTest(kind):
                _, _, ledger = self.launch(kind)
                rec = json.loads((ledger / "chief.json").read_text())
                cli = identities.HARNESSES[kind]["cli"]
                self.assertEqual(rec.get("harness", "claude"), cli)
                # A harness that takes a conversation id at launch is recorded with it; the others by SessionStart.
                self.assertEqual(bool(rec["conv"]), identities.HARNESSES[kind]["preset_id"])

    # Hooks

    def payload(self, kind, event, conv, cwd, command="", prompt=""):
        text = (FIXTURES / kind / f"{event}.json").read_text()
        p = json.loads(text.replace('"CONV"', json.dumps(conv)).replace('"CWD"', json.dumps(str(cwd)))
                       .replace('"COMMAND"', json.dumps(command)).replace('"PROMPT"', json.dumps(prompt)))
        return p

    def hook(self, kind, payload, env=None):
        done = subprocess.run([*CLI, "claim-hook", "--harness", kind], input=json.dumps(payload), cwd=self.root,
                              env=dict(self.env, **(env or {})), capture_output=True, text=True, timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout) if done.stdout.strip() else None

    def denied(self, kind, reply):
        if kind == "antigravity":
            return reply == {"decision": "deny", "reason": "the human merges: cos queue"}
        return reply == {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                                "permissionDecisionReason": "the human merges: cos queue"}}

    def test_every_harness_denies_a_merge_in_its_own_reply_shape(self):
        for kind in self.kinds():
            with self.subTest(kind):
                self.assertTrue(self.denied(kind, self.hook(kind, self.payload(kind, "PreToolUse", "c-1", self.root,
                                                                                GATED))))
                other = self.hook(kind, self.payload(kind, "PreToolUse", "c-1", self.root, "git status"))
                self.assertFalse(self.denied(kind, other))
                self.assertIn(other, ({"decision": "allow"} if kind == "antigravity" else None,))

    def test_every_harness_refuses_a_stop_that_owes_a_wake_in_its_own_reply_shape(self):
        shape = {"claude-code": "block", "codex": "block", "antigravity": "continue"}
        for kind in self.kinds():
            with self.subTest(kind):
                conv = f"{kind}:s-1"
                self.server.replies[f"/restate/call/Owner/{quote(conv, safe='')}/stop"] = {
                    "owed": [{"pr": "https://github.com/o/r/pull/1", "key": "k1", "flags": ["ci-failed"]}],
                    "reason": "answer the WAKE"}
                reply = self.hook(kind, self.payload(kind, "Stop", "s-1", self.root))
                self.assertEqual(reply, {"decision": shape[kind], "reason": "answer the WAKE"})

    def test_a_push_subscribes_the_conversation_of_its_harness(self):
        remote = self.root / "remotes" / "github.com" / "O" / "R.git"
        remote.parent.mkdir(parents=True)
        wt = self.root / "wt"
        for args in (["init", "-q", "--bare", str(remote)], ["init", "-q", "-b", "main", str(wt)],
                     ["-C", str(wt), "commit", "-q", "--allow-empty", "-m", "init"],
                     ["-C", str(wt), "remote", "add", "origin", str(remote)]):
            subprocess.run(["git", *args], check=True, env=self.env)
        for n, kind in enumerate(self.kinds()):
            with self.subTest(kind):
                branch = f"feat-{n}"
                subprocess.run(["git", "-C", str(wt), "checkout", "-q", "-b", branch], check=True, env=self.env)
                subprocess.run(["git", "-C", str(wt), "commit", "-q", "--allow-empty", "-m", branch], check=True,
                               env=self.env)
                subprocess.run(["git", "-C", str(wt), "push", "-q", "-u", "origin", branch], check=True,
                               env=self.env, capture_output=True)
                self.server.log.clear()
                self.hook(kind, self.payload(kind, "PostToolUse", "p-1", wt, f"git push -u origin {branch}"))
                subs = [r for r in self.server.log if r["path"].startswith("/restate/send/Branch/")]
                self.assertEqual([s["body"]["sub"]["conv"] for s in subs], [f"{kind}:p-1"])
                self.assertIn(quote(f"o/r {branch}", safe=""), subs[0]["path"])

    def test_each_event_run_twice_at_once_acts_once(self):
        """A Claude chief runs cos's hooks from its --settings and, where the user's settings carry them too, from
        those: each event twice at once. A push subscribes once, the guard denies both, a SessionEnd leaves one mark;
        Stop and a resume are answered once by Restate (tests/test_durable_pr.py's run-twice cases)."""
        remote, wt = self.root / "remotes" / "github.com" / "O" / "R.git", self.root / "wt2"
        remote.parent.mkdir(parents=True)
        for args in (["init", "-q", "--bare", str(remote)], ["init", "-q", "-b", "main", str(wt)],
                     ["-C", str(wt), "commit", "-q", "--allow-empty", "-m", "init"],
                     ["-C", str(wt), "remote", "add", "origin", str(remote)],
                     ["-C", str(wt), "checkout", "-q", "-b", "twice"],
                     ["-C", str(wt), "push", "-q", "-u", "origin", "twice"]):
            subprocess.run(["git", *args], check=True, env=self.env, capture_output=True)

        def twice(payload):
            procs = [subprocess.Popen([*CLI, "claim-hook", "--harness", "claude-code"], stdin=subprocess.PIPE,
                                      stdout=subprocess.PIPE, text=True, cwd=self.root, env=self.env) for _ in range(2)]
            for p in procs:  # both get their input before either is read: they run at once
                p.stdin.write(json.dumps(payload))
                p.stdin.close()
            return [p.communicate(timeout=30)[0] for p in procs]
        self.server.log.clear()
        twice(self.payload("claude-code", "PostToolUse", "t-1", wt, "git push -u origin twice"))
        self.assertEqual(len([r for r in self.server.log if r["path"].startswith("/restate/send/Branch/")]), 1)
        denies = twice(self.payload("claude-code", "PreToolUse", "t-1", self.root, GATED))
        self.assertTrue(all(self.denied("claude-code", json.loads(d)) for d in denies), denies)
        twice(self.payload("claude-code", "SessionEnd", "t-1", self.root))
        ended = Path(self.env["COS_STATE"]) / ".sessions" / "ended"
        self.assertEqual([p.name for p in ended.iterdir()], ["claude-code:t-1"])

    def test_session_start_records_the_chiefs_conversation_on_every_harness(self):
        for kind in self.kinds():
            with self.subTest(kind):
                ledger = self.root / f"hook-ledger-{kind}"
                ledger.mkdir()
                cli = identities.HARNESSES[kind]["cli"]
                # The hook runs under this test's process, so its pid stands for the chief's.
                (ledger / "chief.json").write_text(json.dumps({
                    "procs": [{"pid": os.getpid(), "start": "x"}], "conv": None, "previous": None, "pane": None,
                    "session": None, "cwd": None, "config": None, "harness": cli}))
                env = {"LEDGER_DIR": str(ledger), "COS_ROLE": "chief", "LEDGER_AS": "driver"}
                self.hook(kind, self.payload(kind, "SessionStart", "c-9", self.root), env)
                rec = json.loads((ledger / "chief.json").read_text())
                if identities.HARNESSES[kind]["preset_id"]:
                    # Claude Code's chief is recorded at launch: a startup here is a headless claude -p from its
                    # shell. A /clear's new conversation is the chief's.
                    self.assertIsNone(rec["conv"])
                    self.hook(kind, dict(self.payload(kind, "SessionStart", "c-9", self.root), source="clear"), env)
                    rec = json.loads((ledger / "chief.json").read_text())
                # A harness that takes no conversation id at launch names it here.
                self.assertEqual(rec["conv"], "c-9")

    def test_session_end_marks_a_clean_exit_by_its_harness_rule(self):
        ended = Path(self.env["COS_STATE"]) / ".sessions" / "ended"
        # Claude Code's /exit is clean. Codex fires SessionEnd (reason other) only on /quit and Ctrl-C twice, never on
        # SIGTERM, SIGHUP or a closed pane (probe e11), so any Codex SessionEnd is clean. agy has no SessionEnd.
        clean = {"claude-code": True, "codex": True}
        for kind in self.kinds():
            if not (FIXTURES / kind / "SessionEnd.json").exists():
                continue
            with self.subTest(kind):
                self.hook(kind, self.payload(kind, "SessionEnd", "e-1", self.root))
                self.assertEqual((ended / f"{kind}:e-1").exists(), clean[kind])
        hangup = dict(self.payload("claude-code", "SessionEnd", "e-2", self.root), reason="other")
        self.hook("claude-code", hangup)
        self.assertFalse((ended / "claude-code:e-2").exists(), "a closed Claude Code pane ends with reason other")

    # Requests

    def prompt(self, kind, conv, text):
        return self.payload(kind, PROMPT_EVENT[kind][0], conv, self.root, prompt=text)

    def chief_env(self, kind):
        ledger = self.root / f"requests-{kind}"
        return ledger, {"LEDGER_DIR": str(ledger), "LEDGER_AS": "driver", "COS_ROLE": "chief"}

    def filed(self, ledger):
        """Each request in the ledger, with its fields: [] when none was filed or the ledger was never written."""
        def ledger_json(*argv):
            return json.loads(subprocess.run(["ledger", *argv, "--json"], env=dict(self.env, LEDGER_DIR=str(ledger)),
                                             capture_output=True, text=True, check=True).stdout)
        if not (ledger / "events.jsonl").exists():
            return []
        return [dict(r, fields=ledger_json("show", r["id"])["fields"]) for r in ledger_json("board", "--all")["requests"]]

    def test_a_chief_files_each_human_prompt_once_as_a_request(self):
        text = "Ship the login fix\nand tell me when it merges."
        for kind in self.kinds():
            with self.subTest(kind):
                ledger, env = self.chief_env(kind)
                first = self.hook(kind, self.prompt(kind, "c-1", text), env)
                # Run again for the same turn, as a second hook config would: the key files it once.
                again = self.hook(kind, self.prompt(kind, "c-1", text), env)
                key = f"{kind}:c-1:{PROMPT_EVENT[kind][1]}"
                self.assertEqual([(r["id"], r["title"], r["from"], r["status"], r["fields"]) for r in self.filed(ledger)],
                                 [("req-1", "Ship the login fix", "human", "pending",
                                   {"kind": "request", "from": "human", "text": text, "key": key})])
                # Only Claude Code is known to read a prompt hook's output: the chief learns the id there.
                told = {"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext":
                                               "cos: filed req-1; ledger set <task> request=req-1 links the work it "
                                               "starts."}}
                self.assertEqual((first, again), (told if kind == "claude-code" else None, None))

    def test_a_pasted_log_past_the_argv_limit_is_filed_whole(self):
        # Linux caps one argument at 128 KiB, macOS all of them at 1 MiB: a prompt past both.
        for size in (200 * 1024, 2 * 1024 * 1024):
            text = "Why does this fail?\n" + "x" * size
            for kind in self.kinds():
                with self.subTest(kind=kind, size=size):
                    ledger, env = self.chief_env(kind)
                    self.hook(kind, self.prompt(kind, f"c-{size}", text), env)
                    texts = [r["fields"]["text"] for r in self.filed(ledger)]
                    self.assertTrue(texts[-1:] == [text], f"filed {[len(t) for t in texts]} chars, sent {len(text)}")

    def test_a_prompt_with_no_turn_key_is_filed_without_one(self):
        for kind in self.kinds():
            with self.subTest(kind):
                ledger, env = self.chief_env(kind)
                payload = self.prompt(kind, "c-1", "Check the deploy")
                for name in ("prompt_id", "turn_id", "initialNumSteps"):
                    payload.pop(name, None)
                self.hook(kind, payload, env)
                self.assertEqual([(r["title"], "key" in r["fields"]) for r in self.filed(ledger)],
                                 [("Check the deploy", False)])

    def test_a_prompt_no_human_typed_files_nothing(self):
        injected = (
            # Claude Code: a background task's completion and Reason mail, each sent as a prompt (captured).
            "<task-notification>\n<task-id>bytury47h</task-id>\n<status>completed</status>\n</task-notification>",
            '<reason-message from="p/cos-request-tracking" agent="claude-code" id="01M8S6FS">\nPROBE: reply ACK.\n'
            "</reason-message>\nFrom p's agent.",
            # Codex exec and agy's TUI send /compact as the prompt (captured); /clear and a command tag likewise.
            "/compact", "/compact keep the queue", "/clear", "<command-name>/compact</command-name>",
            # The lines cos types into a chief: the doorbell's and a resumed agy chief's first.
            doorbell.LINE, chief.AGY_RESUMED, "  \n ")
        for kind in self.kinds():
            with self.subTest(kind):
                ledger, env = self.chief_env(kind)
                for text in injected:
                    self.assertIsNone(self.hook(kind, self.prompt(kind, "c-1", text), env), text)
                if kind == "antigravity":
                    # A later model call of the same turn, after a tool call or a refused stop.
                    self.hook(kind, dict(self.prompt(kind, "c-1", "Ship it"), invocationNum=1), env)
                self.assertEqual(self.filed(ledger), [])

    def test_only_a_chief_files_requests(self):
        subprocess.run(["git", "init", "-q", str(self.root)], check=True, env=self.env)
        for kind in self.kinds():
            with self.subTest(kind):
                ledger = self.root / f"lead-{kind}"
                for env in ({"LEDGER_DIR": str(ledger), "LEDGER_AS": "ana"}, {"COS_ROLE": "chief"}):
                    self.assertIsNone(self.hook(kind, self.prompt(kind, "c-1", "Ship it"), env))
                self.assertEqual((self.filed(ledger), (self.root / ".git" / "ledger").exists()), ([], False))

    def test_a_ledger_reply_the_hook_cannot_read_is_logged(self):
        ledger, env = self.chief_env("claude-code")
        hook_log = self.root / ".sessions" / "hook.log"
        for n, reply in enumerate(("not json", "[]", "{}", "null"), 1):
            with self.subTest(reply):
                self.script("ledger", f"#!/bin/sh\ncat >/dev/null\necho '{reply}'\n")
                self.assertIsNone(self.hook("claude-code", self.prompt("claude-code", "c-1", "Ship it"), env))
                lines = hook_log.read_text().splitlines() if hook_log.exists() else []
                self.assertEqual([line.split(" ", 1)[1].startswith("claude-code:c-1 UserPromptSubmit: ledger request: "
                                                                   "bad reply: ") for line in lines], [True] * n)

    def test_a_hanging_ledger_costs_the_prompt_at_most_its_timeout(self):
        self.script("ledger", "#!/bin/sh\nsleep 30\n")
        ledger, env = self.chief_env("claude-code")
        started = time.monotonic()
        self.assertIsNone(self.hook("claude-code", self.prompt("claude-code", "c-1", "Ship it"), env))
        self.assertLess(time.monotonic() - started, 4.5)
        # The hook's log sits beside the ledger, as cos's state root does.
        self.assertIn("timed out", (self.root / ".sessions" / "hook.log").read_text())

    # Prompts

    def test_the_terms_name_no_harness_tool_and_each_harness_has_its_preface(self):
        for name in ("cos.md", "lead.md"):
            text = (ROOT / "cos" / "agents" / name).read_text()
            found = [(n, m.group()) for n, line in enumerate(text.splitlines(), 1) for m in HARNESS_WORDS.finditer(line)]
            self.assertEqual(found, [], f"{name} names a harness outside its preface")
        for kind in self.kinds():
            self.assertTrue((ROOT / "cos" / "agents" / "harness" / f"{kind}.md").read_text().strip(), kind)

    def test_the_chief_files_each_promise_as_a_request_with_commands_the_ledger_takes(self):
        text = (ROOT / "cos" / "agents" / "cos.md").read_text()
        section = text.partition("\n## Requests\n")[2].split("\n## ")[0]
        commands = re.findall(r"`(ledger [^`]+)`", section)
        self.assertIn('ledger request --promise -- "<what you will do, and when or after what>"', commands)
        self.assertIn('`ledger request --promise -- "held: <the rerun line>"`', text, "a held start is a promise")
        for command in commands + ['ledger request --promise -- "held: <the rerun line>"']:
            with self.subTest(command), contextlib.redirect_stderr(io.StringIO()):
                try:
                    ledger_cli.parser().parse_args(shlex.split(command)[1:])
                except SystemExit:
                    self.fail(f"ledger refuses {command!r}")


if __name__ == "__main__":
    unittest.main()
