"""Drive the historical review comparison through its CLI on a frozen fixture."""
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).with_name("rsi_replay.py")


def review(found=(), *, usd=1, wall=10, wrong=0, material=0, code=0, error=None):
    return {"known_found": found, "usd": usd, "wall_s": wall, "wrong": wrong, "material": material,
            "exit": code, "parse_error": error}


def case(known, *, pilot=False, **reviewers):
    return {"pilot": pilot, "kind": "defect" if known else "clean", "known": known,
            "r3": reviewers, "r2_strict": reviewers, "r2_lenient": reviewers}


class Replay(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.metrics = self.root / "metrics.json"
        known = {"floor": {"severity": "blocker"}, "stairs": {"severity": "real"}}
        cases = {
            "d01": case(known, a=review(["floor"], wrong=1), b=review(["floor"], usd=2, wall=20),
                        c=review(["floor", "stairs"], usd=None, wall=30)),
            "d02": case(known, a=review(), b=review(["stairs"])),
            "d03": case(known, a=review(), b=review(), c=review(code=42)),
            "c01": case({}, a=review(usd=4, wall=40, wrong=1), b=review(usd=5, wall=50, material=1),
                        c=review(usd=6, wall=60, wrong=2, material=3)),
            "d05": case(known, a=review(), b=review(), c=review(error="invalid findings")),
            "d04": case(known, pilot=True, a=review(), b=review(), c=review(["stairs"]), gemini=review(["floor"])),
        }
        pilot = cases["d04"]
        pilot["r3"] = {**pilot["r3"], "gemini": review()}
        self.metrics.write_text(json.dumps(cases))

    def replay(self, *args):
        return subprocess.run([sys.executable, str(SCRIPT), "--metrics", str(self.metrics), *args],
                              cwd=self.root, capture_output=True, text=True, timeout=10)

    def test_paired_comparison_counts_each_known_defect_once_and_names_exclusions(self):
        got = self.replay("--baseline", "a", "b", "--candidate", "a", "c")
        self.assertEqual((got.returncode, got.stderr), (0, ""))
        self.assertIn("held-out (r3): 2/5 paired cases, clean controls 1", got.stdout)
        self.assertIn("excluded d02: c missing\nexcluded d03: c exit 42\nexcluded d05: c parse error", got.stdout)
        self.assertIn("baseline a + b\n  known defects found 1/2 (weighted 3/4)", got.stdout)
        self.assertIn("candidate a + c\n  known defects found 2/2 (weighted 4/4)", got.stdout)
        self.assertIn("wrong findings 2, 1 on clean controls\n  material findings on clean controls 1", got.stdout)
        self.assertIn("wrong findings 4, 3 on clean controls\n  material findings on clean controls 3", got.stdout)
        self.assertIn("review cost USD 12.00 (4/4 runs), total review time 120s (4/4 runs)", got.stdout)
        self.assertIn("review cost USD 11.00 (3/4 runs), total review time 140s (4/4 runs)", got.stdout)
        self.assertNotIn("d04", got.stdout)

    def test_pilot_can_compare_a_reviewer_absent_from_held_out(self):
        args = ("--baseline", "a", "--candidate", "gemini", "--grades", "r2_strict")
        got = self.replay(*args, "--split", "pilot")
        self.assertEqual((got.returncode, got.stderr), (0, ""))
        self.assertIn("pilot (r2_strict): 1/1 paired cases, clean controls 0", got.stdout)
        self.assertIn("candidate gemini\n  known defects found 1/2 (weighted 3/4)", got.stdout)
        missing = self.replay(*args)
        self.assertEqual(missing.returncode, 1)
        self.assertIn("no paired cases", missing.stderr)
        self.assertIn("excluded d01: gemini missing", missing.stdout)
        self.assertNotIn("known defects found", missing.stdout)

    def test_refuses_unknown_or_repeated_reviewers(self):
        for candidate, reason in ((["missing"], "unknown reviewer"), (["a", "a"], "repeated reviewer")):
            got = self.replay("--baseline", "a", "--candidate", *candidate)
            self.assertEqual(got.returncode, 2)
            self.assertIn(reason, got.stderr)

    def test_missing_and_invalid_metrics_have_a_cause(self):
        self.metrics.unlink()
        for contents, reason in ((None, "No such file"), ("{", "Expecting")):
            if contents is not None:
                self.metrics.write_text(contents)
            got = self.replay("--baseline", "a", "--candidate", "b")
            self.assertEqual((got.returncode, got.stdout), (1, ""))
            self.assertIn("metrics.json", got.stderr)
            self.assertIn(reason, got.stderr)

    def test_documented_default_matches_the_frozen_data(self):
        got = subprocess.run([sys.executable, str(SCRIPT)], cwd=self.root, capture_output=True, text=True, timeout=10)
        self.assertEqual((got.returncode, got.stderr), (0, ""))
        example = re.search(r"```text\n(.*?)```", SCRIPT.with_suffix(".md").read_text(), re.DOTALL)
        self.assertIsNotNone(example)
        self.assertEqual(got.stdout, example[1])
