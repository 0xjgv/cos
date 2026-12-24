"""From two launches on the same release through the ledger to cos report, with no live sessions."""
import hashlib
import shutil
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lab import BRIEF, Lab, ROOT  # noqa: E402


class Intervention(unittest.TestCase):
    def test_compare_two_builds_of_one_release(self):
        with Lab() as lab:
            # Give each launch a separate package, as on two machines sharing a ledger.
            for number, (task, commit) in enumerate((("first", "a1234567"), ("fix-callers", "b7654321")), 1):
                src = lab.root / commit
                shutil.copytree(ROOT / "cos", src / "cos", ignore=shutil.ignore_patterns("__pycache__"))
                (src / "cos/__init__.py").write_text(f'__version__ = "1.2.3"\n__commit__ = "{commit}"\n')
                lab.runs(src)
                brief = lab.home / f"{task}.md"
                brief.write_text(BRIEF)
                launch = lab.run("cos", "start", task, "--repo", str(lab.repo), "--branch", f"feat-{task}",
                                 "--title", task, "--brief", str(brief), "--done", "Done")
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
