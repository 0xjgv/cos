import os
import subprocess
import sys
import unittest
from pathlib import Path

BIN = Path(__file__).resolve().parents[1] / "cos" / "bin"
sys.path.insert(0, str(BIN))
import identities  # noqa: E402

IDS = ("CODEX_THREAD_ID", "CLAUDE_CODE_SESSION_ID", "ANTIGRAVITY_CONVERSATION_ID")


class Harnesses(unittest.TestCase):
    def test_each_harness_names_its_conversation_by_kind(self):
        for kind in ("claude-code", "codex", "antigravity"):
            self.assertEqual(identities.conversation(f"{kind}:a-1").groups(), (kind, "a-1"))
        for bad in ("agy:a-1", "claude:a-1", "antigravity:a b", "antigravity:a:b", "antigravity:"):
            self.assertIsNone(identities.conversation(bad), bad)

    def test_the_calling_conversation_prefers_codex_then_claude_then_antigravity(self):
        env = {"ANTIGRAVITY_CONVERSATION_ID": "g", "CLAUDE_CODE_SESSION_ID": "c", "CODEX_THREAD_ID": "x"}
        self.assertEqual(identities.current(env), "codex:x")
        del env["CODEX_THREAD_ID"]
        self.assertEqual(identities.current(env), "claude-code:c")
        del env["CLAUDE_CODE_SESSION_ID"]
        self.assertEqual(identities.current(env), "antigravity:g")
        self.assertEqual(identities.current({"PATH": "/bin"}), "")

    def test_acting_as_an_antigravity_conversation_sets_its_id_and_reasons_agent(self):
        base = {"PATH": "/bin", "CLAUDE_CODE_SESSION_ID": "c", "CLAUDECODE": "1", "CODEX_THREAD_ID": "x",
                "REASON_NETWORK_AGENT": "claude-code", "REASON_NETWORK_SESSION": "c"}
        env = identities.as_conversation("antigravity:g-1", base)
        self.assertEqual({k: env.get(k) for k in (*IDS, "CLAUDECODE", "REASON_NETWORK_AGENT", "REASON_NETWORK_SESSION")},
                         {"CODEX_THREAD_ID": None, "CLAUDE_CODE_SESSION_ID": None, "ANTIGRAVITY_CONVERSATION_ID": "g-1",
                          "CLAUDECODE": None, "REASON_NETWORK_AGENT": "antigravity", "REASON_NETWORK_SESSION": "g-1"})
        self.assertEqual(env["PATH"], "/bin")

    def test_acting_as_claude_drops_an_inherited_antigravity_identity(self):
        base = {"ANTIGRAVITY_CONVERSATION_ID": "g", "REASON_NETWORK_AGENT": "antigravity", "REASON_NETWORK_SESSION": "g"}
        env = identities.as_conversation("claude-code:c-1", base)
        self.assertEqual(env, {"CLAUDE_CODE_SESSION_ID": "c-1"})
        self.assertEqual(identities.as_conversation("codex:x-1", base), {"CODEX_THREAD_ID": "x-1"})

    def test_the_env_command_gives_bash_the_arguments_of_env(self):
        clean = {k: v for k, v in os.environ.items() if k not in IDS}
        run = lambda *a, env=clean: subprocess.run([sys.executable, str(BIN / "identities.py"), *a], env=env,
                                                   capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=10)
        got = run("env", "antigravity:g-1")
        self.assertEqual(got.returncode, 0, got.stderr)
        args = got.stdout.splitlines()
        out = subprocess.run(["env", "-i", "CLAUDECODE=1", "CLAUDE_CODE_SESSION_ID=c", "env", *args, "env"],
                             capture_output=True, text=True, check=True).stdout.splitlines()
        self.assertEqual(sorted(out), ["ANTIGRAVITY_CONVERSATION_ID=g-1", "REASON_NETWORK_AGENT=antigravity",
                                       "REASON_NETWORK_SESSION=g-1"])
        self.assertEqual(run("env", "bogus").returncode, 2)
        self.assertEqual(run("current").stdout, "")
        self.assertEqual(run("current", env=dict(clean, ANTIGRAVITY_CONVERSATION_ID="g")).stdout, "antigravity:g")


if __name__ == "__main__":
    unittest.main()
