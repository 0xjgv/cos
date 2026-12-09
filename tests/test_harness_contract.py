"""The harness contract: what a session's hooks must do on each harness cos supports, run over identities.HARNESSES
against the hook payloads each harness really sent (tests/fixtures/hooks/<kind>/), and what the chief gets from
`cos chief` on Claude Code, against a stub claude."""
import contextlib
import io
import json
import os
import re
import shlex
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "cos" / "bin"))
sys.path.insert(0, str(ROOT))
import claim  # noqa: E402
import identities  # noqa: E402
from cos.ledger import cli as ledger_cli  # noqa: E402

CLI = [sys.executable, "-m", "cos.cli"]
FIXTURES = ROOT / "tests" / "fixtures" / "hooks"
IDENTITY = ("CLAUDECODE", "CLAUDE_CODE_SESSION_ID", "CODEX_THREAD_ID", "ANTIGRAVITY_CONVERSATION_ID",
            "REASON_NETWORK_AGENT", "REASON_NETWORK_SESSION")
ROLE = ("LEDGER_DIR", "LEDGER_AS", "COS_ROLE")
# The events whose hooks cos itself passes to the chief: all it reads, PreCompact too.
CHIEF_EVENTS = {"SessionStart", "UserPromptSubmit", "PreToolUse", "PostToolUse", "Stop", "SessionEnd", "PreCompact"}
# The event each harness sends per human prompt, and its turn key there (tests/fixtures/hooks/<kind>/<event>.json).
PROMPT_EVENT = {"claude-code": ("UserPromptSubmit", "7af6f4bb-d933-4fbe-9518-e9396271c6cf"),
                "codex": ("UserPromptSubmit", "01a23266-3f88-7a61-bf45-3a1f19fe4782"),
                "antigravity": ("PreInvocation", "1")}
# Words that name one harness's tool, path or variable: cos.md and lead.md leave them to the per-harness preface.
HARNESS_WORDS = re.compile(r"\bClaude\b|\bCodex\b|\bAntigravity\b|\bagy\b|~/\.(?:claude|codex|gemini)\b"
                           r"|CLAUDE_CODE_SESSION_ID|CODEX_THREAD_ID|ANTIGRAVITY_CONVERSATION_ID"
                           r"|run_in_background|\bAgent tool\b|call_mcp_tool|\brun_command\b|\bBash\b")
GATED = "gh pr merge 7 --squash"


class Contract(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="cos harness ")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.home = self.root / "home"
        self.home.mkdir()
        self.state = self.root / "state"
        self.state.mkdir()
        (self.state / "machine.json").write_text(json.dumps({"reason": "m", "person": "m-person",
                                                             "stop_gate": "block"}))
        self.env = {k: v for k, v in os.environ.items() if k not in (*IDENTITY, *ROLE, "COS_CHIEF_FORCE")}
        self.env.update(PATH=f"{self.bin}:{os.environ['PATH']}", PYTHONPATH=str(ROOT), HOME=str(self.home),
                        COS_STATE=str(self.state), REX_BLOCK="",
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

    def launch(self):
        """cos chief run against a stub claude, from a shell that carries another session's identity: (the stub's
        argv, its env, the ledger)."""
        report = self.root / "claude.json"
        self.script("claude", f"#!{sys.executable}\nimport json, os, sys\n"
                              f"open({str(report)!r}, 'w').write(json.dumps([sys.argv[1:], dict(os.environ)]))\n")
        ledger = self.root / "ledger-claude"
        env = dict(self.env, LEDGER_DIR=str(ledger), CLAUDECODE="1", CLAUDE_CODE_SESSION_ID="outer",
                   CODEX_THREAD_ID="outer", ANTIGRAVITY_CONVERSATION_ID="outer", REASON_NETWORK_AGENT="x",
                   REASON_NETWORK_SESSION="outer")
        done = subprocess.run([*CLI, "chief"], cwd=self.root, env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        argv, got = json.loads(report.read_text())
        return argv, got, ledger.resolve()

    def value(self, argv, flag):
        return [argv[i + 1] for i, a in enumerate(argv[:-1]) if a == flag]

    def hooks(self, argv):
        """{event: [the commands cos passed for it]}."""
        given = json.loads(self.value(argv, "--settings")[-1]).get("hooks") or {}
        return {e: [h["command"] for g in groups for h in g.get("hooks", [g])] for e, groups in given.items()}

    def test_the_chief_gets_its_terms_after_its_preface(self):
        argv, _, _ = self.launch()
        terms = "\n".join(self.value(argv, "--append-system-prompt"))
        self.assertIn("# Chief of staff", terms)
        preface = (ROOT / "cos" / "agents" / "harness" / "claude-code.md").read_text().strip()
        self.assertIn(preface, terms)
        self.assertLess(terms.index(preface), terms.index("# Chief of staff"))

    def test_the_chief_runs_on_fable_at_high_effort_and_low_verbosity_set_per_session(self):
        argv, _, _ = self.launch()
        self.assertEqual(self.value(argv, "--model"), ["fable"])
        self.assertEqual(self.value(argv, "--effort"), ["high"])
        self.assertEqual(json.loads(self.value(argv, "--settings")[-1])["outputStyle"], "Concise")
        self.assertEqual(sorted(p.name for p in self.home.iterdir()), [], "a launch writes nothing under HOME")

    def test_the_chief_skips_permission_prompts(self):
        argv, _, _ = self.launch()
        self.assertIn("--dangerously-skip-permissions", argv)

    def test_the_chief_runs_cos_claim_hook_on_every_event_cos_passes(self):
        argv, _, _ = self.launch()
        want = {e: ["cos claim-hook --harness claude-code || true"] for e in CHIEF_EVENTS}
        # The chief's terms reload: /restart and /compact keep the terms it launched with.
        want["SessionStart"].append("cos terms --hook || true")
        want["SessionStart"].append("ledger _hook session-start --channel-only || true")
        self.assertEqual(self.hooks(argv), want)

    def test_the_chief_drops_the_identity_it_inherited(self):
        _, env, ledger = self.launch()
        self.assertEqual({k: env.get(k) for k in IDENTITY}, dict.fromkeys(IDENTITY))
        self.assertEqual({k: env.get(k) for k in ROLE},
                         {"LEDGER_DIR": str(ledger), "LEDGER_AS": "driver", "COS_ROLE": "chief"})

    def test_the_chief_is_recorded_with_the_conversation_it_launched_as(self):
        _, _, ledger = self.launch()
        rec = json.loads((ledger / "chief.json").read_text())
        self.assertNotIn("harness", rec)
        self.assertTrue(rec["conv"])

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

    def seed(self, *rows):
        """Write rows (kind, key, doc) to the state root's wakes.db, as wakes.py does."""
        code = ("import json, sys, wakes\nwith wakes.write() as tx:\n"
                "    for row in json.loads(sys.argv[1]):\n        tx.put(*row)")
        subprocess.run([sys.executable, "-c", code, json.dumps(rows)], check=True,
                       env=dict(self.env, PYTHONPATH=str(ROOT / "cos" / "bin")))

    def doc(self, kind, key):
        with contextlib.closing(sqlite3.connect(self.state / "wakes.db")) as db:
            row = db.execute("SELECT doc FROM docs WHERE kind = ? AND key = ?", (kind, key)).fetchone()
        return json.loads(row[0]) if row else None

    def denied(self, kind, reply, reason=claim.GATED_REASON):
        if kind == "antigravity":
            return reply == {"decision": "deny", "reason": reason}
        return reply == {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                                "permissionDecisionReason": reason}}

    def test_every_harness_denies_a_merge_and_a_pattern_kill_in_its_own_reply_shape(self):
        for kind in self.kinds():
            with self.subTest(kind):
                self.assertTrue(self.denied(kind, self.hook(kind, self.payload(kind, "PreToolUse", "c-1", self.root,
                                                                                GATED))))
                kill = self.hook(kind, self.payload(kind, "PreToolUse", "c-1", self.root, "pkill -f 'cos check'"))
                self.assertTrue(self.denied(kind, kill, claim.KILL_REASON), kill)
                other = self.hook(kind, self.payload(kind, "PreToolUse", "c-1", self.root, "git status"))
                self.assertFalse(self.denied(kind, other))
                self.assertIn(other, ({"decision": "allow"} if kind == "antigravity" else None,))

    def test_every_harness_refuses_a_stop_that_owes_a_wake_in_its_own_reply_shape(self):
        shape = {"claude-code": "block", "codex": "block", "antigravity": "continue"}
        for kind in self.kinds():
            with self.subTest(kind):
                conv, url = f"{kind}:s-1", f"https://github.com/o/r/pull/{len(kind)}"
                # conv owns the PR and holds its delivered wake, which the PR's last read still flags.
                pending = {"key": "k1", "to": conv, "phase": "delivered", "at": "2026-01-01T00:00:00Z", "tried": [],
                           "gen": "g"}
                self.seed(["PR", url, {"subscribers": [{"conv": conv, "status": "active", "via": "push"}],
                                       "owner": conv, "pending": pending,
                                       "last": {"state": "OPEN", "flags": ["ci-failed"], "wake_key": "k1"},
                                       "sessions": {conv: {"wake": {"key": "k1", "at": 0}}}}])
                reply = self.hook(kind, self.payload(kind, "Stop", "s-1", self.root))
                self.assertEqual(reply["decision"], shape[kind], reply)
                self.assertTrue(reply["reason"].startswith(
                    f"cos: the WAKE packet above for {url} (ci-failed) is not answered.\n"), reply)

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
                self.hook(kind, self.payload(kind, "PostToolUse", "p-1", wt, f"git push -u origin {branch}"))
                subs = (self.doc("Branch", f"o/r {branch}") or {}).get("subscribers")
                self.assertEqual([s["conv"] for s in subs or []], [f"{kind}:p-1"])

    def test_each_event_run_twice_at_once_acts_once(self):
        """A Claude chief runs cos's hooks from its --settings and, where the user's settings carry them too, from
        those: each event twice at once. A push subscribes once, the guard denies both, a SessionEnd leaves one
        mark."""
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
        twice(self.payload("claude-code", "PostToolUse", "t-1", wt, "git push -u origin twice"))
        self.assertEqual([s["conv"] for s in self.doc("Branch", "o/r twice")["subscribers"]], ["claude-code:t-1"])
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
                # The chief's own session names its conversation here: a Codex or agy chief's first, a Claude Code chief's after a /clear.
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
        text = "Why does this fail?\n" + "x" * (2 * 1024 * 1024)
        for kind in self.kinds():
            with self.subTest(kind=kind):
                ledger, env = self.chief_env(kind)
                self.hook(kind, self.prompt(kind, "c-1", text), env)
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
            # A line cos types into a chief: a reopen's first prompt.
            "cos: restarted onto 2.1.400.", "  \n ")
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
        for kind in ("claude-code", "codex"):  # the harnesses a chief or a lead runs on
            self.assertTrue((ROOT / "cos" / "agents" / "harness" / f"{kind}.md").read_text().strip(), kind)

    def test_the_chief_files_each_promise_as_a_request_with_commands_the_ledger_takes(self):
        text = (ROOT / "cos" / "agents" / "cos.md").read_text()
        section = text.partition("\n## Requests\n")[2].split("\n## ")[0]
        commands = re.findall(r"`(ledger [^`]+)`", section)
        self.assertIn('ledger request --promise --when "<terms>" -- "<what you will do>"', commands)
        self.assertIn('ledger set <req> when="<terms>"', commands)
        held = "ledger request --promise --when 'queue<N' -- 'held: <the rerun line>'"
        self.assertIn(f"`{held}`", text, "a held start is the promise cos start prints, which fires when a slot frees")
        for command in commands + [held]:
            with self.subTest(command), contextlib.redirect_stderr(io.StringIO()):
                try:
                    ledger_cli.parser().parse_args(shlex.split(command)[1:])
                except SystemExit:
                    self.fail(f"ledger refuses {command!r}")


if __name__ == "__main__":
    unittest.main()
