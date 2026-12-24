"""Exercise cos report through scratch ledger histories and launches, with no live sessions."""
import hashlib
import shutil
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lab import BRIEF, Lab, ROOT, STUBS  # noqa: E402


class Intervention(unittest.TestCase):
    def test_live_worker_advanced_before_the_launch_was_recorded(self):
        with Lab() as lab:
            start = ("cos", "start", "a", "--repo", str(lab.repo), "--branch", "feat-a", "--title", "A",
                     "--brief", str(lab.home / "brief.md"), "--done", "Done")
            lab.sh(*start)
            for state in ("active", "review", "blocked"):
                lab.sh("ledger", "set", "a", f"state={state}", "cos_build=", "terms_digest=",
                       "launch_pending=a1234567 0123456789abcdef")
                lab.sh(*start)
                task = lab.task("a")
                self.assertEqual(task["state"], state)
                self.assertEqual(task["fields"].get("cos_build"), "a1234567")
                self.assertEqual(task["fields"].get("terms_digest"), "0123456789abcdef")
                self.assertNotIn("launch_pending", task["fields"])
            self.assertEqual(lab.get("launches"), ["a"])

    def test_failed_launch_records_recurred_before_we_tracked_builds(self):
        # Two pre-merge findings and a control from the cross-family review corpus.
        with Lab() as lab:
            for task, number, lesson in (
                ("cos-one-chief", 158, "a failed launch replaced the previous chief record"),
                ("cos-lead-permission-mode", 161, "a failed launch left its permission mode on the task"),
                ("cos-two-chiefs", 182, None),
            ):
                lab.sh("ledger", "new", task, task, "--lead", task)
                lab.sh("ledger", "set", task, "state=active")
                if lesson:
                    lab.sh("ledger", "say", task, f"lesson: [failed-launch-record] {lesson}")
                lab.sh("ledger", "set", task, f"pr=https://github.com/0xjgv/cos/pull/{number}", "state=done")
            before = (lab.ledger / "events.jsonl").read_bytes()
            report = lab.sh("cos", "report")
            self.assertEqual((lab.ledger / "events.jsonl").read_bytes(), before)
            replay = (ROOT / "docs/experiments/failed-launch-record.md").read_text()
            example = replay.split("```text\n", 1)[1].split("```", 1)[0]
            self.assertIn("[failed-launch-record] 2/3 affected, confirmed escapes 0", example)
            self.assertIn(example, report)

    def test_compare_two_builds_of_one_release(self):
        with Lab() as lab:
            # Give each launch a separate package, as on two machines sharing a ledger.
            for number, (task, commit) in enumerate((("first", "a1234567"), ("fix-callers", "b7654321")), 1):
                src = lab.root / commit
                shutil.copytree(ROOT / "cos", src / "cos", ignore=shutil.ignore_patterns("__pycache__"))
                (src / "cos/__init__.py").write_text(f'__version__ = "1.2.3"\n__commit__ = "{commit}"\n')
                brief = lab.home / f"{task}.md"
                brief.write_text(BRIEF)
                start = ("cos", "start", task, "--repo", str(lab.repo), "--branch", f"feat-{task}",
                         "--title", task, "--brief", str(brief), "--done", "Done")
                if number == 2:
                    # The first build tries to launch this task but only the second succeeds.
                    lab.stub("rex-agents", 'if a[:1] == ["launch"] and "--help" not in a: sys.exit("Rex is down")\n'
                             + STUBS["rex-agents"])
                    failed = lab.run(*start)
                    self.assertEqual(failed.returncode, 1)
                    self.assertIn("launch failed: Rex is down", failed.stderr)
                    lab.stub("rex-agents", STUBS["rex-agents"])
                lab.runs(src)
                launch = lab.run(*start)
                self.assertEqual(launch.returncode, 0, launch.stderr)
                fields = lab.task(task)["fields"]
                digest = hashlib.sha256(brief.with_suffix(".terms.md").read_bytes()).hexdigest()[:16]
                self.assertEqual((fields["sha"], fields.get("cos_build"), fields.get("terms_digest")),
                                 ("cos-1.2.3", commit, digest))
                lab.sh("ledger", "set", task, f"pr=https://github.com/o/repo/pull/{number}", "state=done")
            lab.sh("ledger", "say", "first", "lesson: [missed-caller] forgot the CLI")
            lab.sh("ledger", "set", "fix-callers", "intervention=missed-caller:a1234567:b7654321")
            report = lab.sh("cos", "report", "--since", "30")
            self.assertIn("baseline a1234567: 1 merged: first\n      [missed-caller] lessons 1/1", report)
            self.assertIn("candidate b7654321: 1 merged: fix-callers\n      [missed-caller] lessons 0/1", report)
            lab.sh("ledger", "set", "fix-callers", "intervention=")
            cleared = lab.sh("cos", "report", "--since", "30")
            self.assertNotIn("missed-caller", cleared)
            for commit in ("a1234567", "b7654321"):
                self.assertIn(commit, cleared)
