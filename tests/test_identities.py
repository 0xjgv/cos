import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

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


class Worker(unittest.TestCase):
    """task_worker(), the conversation rex-agents records for a task's worker, against a temp record and ledger."""

    OWNER, CONV = "claude-code:chief-1", "claude-code:lead-1"

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.ledger, self.wt = self.tmp / "state" / "Proj", self.tmp / "wt"
        for folder in (self.ledger, self.tmp / "state" / "other", self.wt):
            folder.mkdir(parents=True)
        (self.tmp / "link").symlink_to(self.ledger)
        env = mock.patch.dict(os.environ, {"XDG_STATE_HOME": str(self.tmp / "xdg")})
        env.start()
        self.addCleanup(env.stop)
        self.task = {"id": "t1", "lead": "t1", "fields": {"owner": self.OWNER, "worktree": str(self.wt)}}

    def launched(self, ledger, task="t1", cwd=None):
        """The record of a worker launched for task with LEDGER_DIR spelled ledger."""
        record = self.tmp / "xdg/rex-agents/workers" / identities.owner_hash(self.OWNER) / "t1.json"
        record.parent.mkdir(parents=True, exist_ok=True)
        record.write_text(json.dumps({"kind": "claude", "id": "lead-1", "cwd": str(cwd or self.wt),
                                      "env": [f"LEDGER_DIR={ledger}", f"LEDGER_AS={task}", "COS_PROFILE=fast"]}))

    def one_worker(self, spelled):
        for at_launch in spelled:
            for asked in spelled:
                with self.subTest(at_launch=at_launch, asked=asked):
                    self.launched(at_launch)
                    self.assertTrue(identities.same(at_launch, asked))
                    self.assertEqual(identities.task_worker(str(asked), self.task), (self.CONV, "fast", None))

    def test_a_worker_is_its_tasks_when_its_ledger_was_a_link_at_launch_and_no_other_ledgers_tasks_or_folders(self):
        # AGENTS.md's path-identity Check: a link and its target are one folder, and two folders are two.
        self.one_worker([self.ledger, self.tmp / "link"])
        for at_launch, task, cwd in ((self.tmp / "state" / "other", "t1", None), (self.ledger, "t2", None),
                                     (self.ledger, "t1", self.tmp), (self.tmp / "state" / "gone", "t1", None)):
            with self.subTest(at_launch=at_launch, task=task, cwd=cwd):
                self.launched(at_launch, task, cwd)
                self.assertEqual(identities.task_worker(str(self.ledger), self.task), (None, None, None))
        self.assertFalse(identities.same(self.ledger, self.tmp / "state" / "other"))
        self.assertFalse(identities.same(self.tmp / "state" / "gone", self.tmp / "state" / "gone"))

    def test_a_worker_is_its_tasks_when_its_ledger_was_typed_in_another_case_at_launch(self):
        # The rest of that Check: on a disk that folds case, one folder in two cases is one.
        if not (self.tmp / "state" / "PROJ").exists():
            self.skipTest("this disk keeps case apart")
        self.one_worker([self.ledger, self.tmp / "state" / "proj", self.tmp / "STATE" / "PROJ"])


if __name__ == "__main__":
    unittest.main()
