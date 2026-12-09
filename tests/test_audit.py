"""Covers `cos audit` (cos/bin/audit.py) on hand-written transcripts in a temp config home: each signal and its
file:line, the subagents' transcripts read, near-miss paths and names not counted, a copied tool call counted once,
the exit codes, and a task resolved through a stub `ledger` to its lead's transcript."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "cos/bin/audit.py"
CONV = "0b7e3c1a-1111-2222-3333-444455556666"


def use(uid, name, **inp):
    return {"type": "assistant", "message": {"id": "m" + uid, "role": "assistant", "content": [
        {"type": "text", "text": "ok"}, {"type": "tool_use", "id": uid, "name": name, "input": inp}]}}


def write(path, records):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in records))


class AuditTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(subprocess.run, ["rm", "-rf", str(self.tmp)])
        project = self.tmp / "claude/projects/-w"
        self.main = project / f"{CONV}.jsonl"
        copied = use("t1", "Skill", skill="deslop", args="scope")
        write(self.main, [
            {"type": "user", "message": {"role": "user", "content": "go"}},
            copied,
            use("t2", "Read", file_path="/p/skills/deslop-extra/SKILL.md"),
            use("t3", "Bash", command="P=/p/skills; cat $P/blast-radius/SKILL.md | head"),
            use("t4", "Skill", skill="pstack:poteto-mode"),
        ])
        self.sub = project / CONV / "subagents/agent-a1.jsonl"
        write(self.sub, [
            copied,
            use("t5", "Read", file_path="/p/skills/no-comments/SKILL.md.bak"),
            use("t6", "Agent", subagent_type="pstack:comment-sicko", prompt="review"),
            use("t7", "Read", file_path="/p/skills/fresh/SKILL.md"),
        ])
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir()
        task = {"id": "lead-1", "lead": "lead-1", "fields": {"lead_conversation": f"claude-code:{CONV}"}}
        (bin_dir / "ledger").write_text(
            "#!/bin/sh\n[ \"$1 $2 $3\" = 'show --json lead-1' ] || exit 1\ncat <<'EOF'\n" + json.dumps(task) + "\nEOF\n")
        (bin_dir / "ledger").chmod(0o755)
        self.env = dict(os.environ, PATH=f"{bin_dir}:{os.environ['PATH']}", CLAUDE_CONFIG_DIR=str(self.tmp / "claude"),
                        COS_LEAD_CONFIG="", HOME=str(self.tmp))

    def audit(self, *args):
        return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True, env=self.env)

    def test_reports_each_signal_where_it_was_seen(self):
        got = self.audit(str(self.main), "deslop", "blast-radius", "no-comments", "poteto-mode", "fresh")
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertEqual(got.stdout.splitlines(), [
            f"deslop: skill {self.main}:2",
            f"blast-radius: read {self.main}:4",
            f"no-comments: agent {self.sub}:3",
            f"poteto-mode: skill {self.main}:5",
            f"fresh: read {self.sub}:4",
        ])

    def test_a_skill_with_no_signal_exits_1(self):
        got = self.audit(str(self.main), "deslop", "deslop-extr", "comment-sicko")
        self.assertEqual(got.returncode, 1)
        self.assertEqual(got.stdout.splitlines(), [
            f"deslop: skill {self.main}:2", "deslop-extr: none", "comment-sicko: none"])

    def test_a_task_names_its_leads_transcript(self):
        got = self.audit("lead-1", "deslop")
        self.assertEqual((got.returncode, got.stdout), (0, f"deslop: skill {self.main}:2\n"), got.stderr)

    def test_no_transcript_or_bad_usage_exits_2(self):
        for args in (("other-task", "deslop"), (str(self.tmp / "gone.jsonl"), "deslop"), (str(self.main),),
                     (str(self.main), "--json")):
            got = self.audit(*args)
            self.assertEqual((got.returncode, got.stdout), (2, ""), args)

    def test_agent_after_needs_a_timestamp(self):
        sys.path.insert(0, str(SCRIPT.parent))
        import audit
        agent = use("t8", "Agent", subagent_type="general-purpose")
        write(self.main, [agent])
        self.assertIsNone(audit.agent_after(str(self.main), 0))
        write(self.main, [dict(agent, timestamp="2026-01-01T00:00:01Z")])
        self.assertEqual(audit.agent_after(str(self.main), 0), ("general-purpose", str(self.main), 1))
        got = self.audit("--agent-after", "0", str(self.main))
        self.assertEqual((got.returncode, got.stdout), (2, ""), got.stderr)


if __name__ == "__main__":
    unittest.main()
