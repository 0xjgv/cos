"""Global RSI sees aggregate evidence across ledgers, with no live model, clone scan or real state."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lab import Lab  # noqa: E402


class Sweep(unittest.TestCase):
    def setUp(self):
        self.lab = lab = Lab()
        self.addCleanup(lab.__exit__, None, None, None)
        lab.env["XDG_CONFIG_HOME"] = str(lab.home / ".config")
        for repo in ("alpha", "beta"):
            lab.env["LEDGER_DIR"] = str(lab.state / repo)
            lab.sh("ledger", "new", "shared", "private title")
            lab.sh("ledger", "set", "shared", "state=active", f"pr=https://github.com/internal/{repo}/pull/7")
            lab.sh("ledger", "say", "shared", "lesson: [caller] private details")
            lab.sh("ledger", "say", "shared", "lesson: [caller] repeated")
        lab.sh("ledger", "say", "shared", "outcome: [caller] https://github.com/internal/alpha/pull/7 private")
        lab.sh("ledger", "say", "shared", "outcome: [clean] abc123 no defect")
        lab.sh("ledger", "say", "shared", "lesson: free text")
        lab.sh("ledger", "say", "shared", "send-back: [design] private")
        lab.sh("ledger", "say", "shared", "send-back: [private-origin] private")
        lab.sh("ledger", "say", "shared", "open_risk: [inherited] private")
        lab.sh("ledger", "say", "shared", "outcome: [broken]")
        (lab.state / "alias").symlink_to(lab.state / "beta")

    def test_sweep_counts_distinct_changes_and_shares_only_aggregates(self):
        lab = self.lab
        before = lab.snap()
        report = lab.sh("cos", "report", "--all")
        self.assertEqual(lab.snap(), before)
        self.assertIn("3 ledgers", report)
        self.assertIn("[caller] 2 affected, 2 repos, 2 with lessons, 1 with confirmed escapes", report)
        self.assertIn("unclassified lessons 1, unclassified outcomes 1", report)
        self.assertIn("send-back [design] 1", report)
        self.assertIn("send-back [unclassified] 1", report)
        self.assertIn("open_risk [inherited] 1", report)
        for word in ("private", "free text", "shared", "alpha", "beta", "internal", "clean"):
            self.assertNotIn(word, report)
        lab.sh("cos", "teammate", "new", "rsi", "--global")
        lab.stub("claude", """print(json.dumps({"result": a[a.index("-p")+1], "session_id": "test"}))""")
        answer = lab.sh("cos", "teammate", "ask", "rsi", "sweep")
        self.assertIn(report.strip(), answer)
        self.assertNotIn("[caller]", lab.sh("cos", "teammate", "ask", "rsi", "ordinary question"))

    def test_scoped_teammate_does_not_get_the_sweep(self):
        lab = self.lab
        lab.stub("claude", """print(json.dumps({"result": a[a.index("-p")+1], "session_id": "test"}))""")
        lab.sh("cos", "teammate", "new", "rsi", "--description", "A different local role")
        self.assertNotIn("[caller]", lab.sh("cos", "teammate", "ask", "rsi", "sweep"))

    def test_sweep_counts_proposals_across_ledgers_without_their_details(self):
        lab = self.lab
        for repo in ("alpha", "beta"):
            lab.env["LEDGER_DIR"] = str(lab.state / repo)
            lab.sh("ledger", "set", "shared", "rsi=caller", "rsi_method=regression-test", "rsi_evidence=private",
                   "rsi_hypothesis=private", "rsi_change=private", "rsi_baseline=private", "rsi_test=private",
                   "rsi_guard=private", "rsi_rollback=private")
        lab.sh("ledger", "set", "shared", "rsi_stage=rejected", "rsi_decision=private")
        report = lab.sh("cos", "report", "--all")
        self.assertIn("[caller] regression-test rejected 1", report)
        self.assertIn("[caller] regression-test proposed 1", report)
        self.assertIn("regression-test: 2 proposals", report)
        self.assertIn("pending 1/2, retired 0/2, rejected 1/2", report)
        for word in ("private", "shared", "alpha", "beta"):
            self.assertNotIn(word, report)
        lab.sh("ledger", "set", "shared", "rsi_stage=retained")
        bad = lab.run("cos", "report", "--all")
        self.assertEqual(bad.returncode, 1)
        self.assertIn("missing rsi_eval, rsi_result", bad.stderr)

    def test_a_broken_ledger_fails_the_sweep_before_a_model_runs(self):
        lab = self.lab
        lab.sh("cos", "teammate", "new", "rsi", "--global")
        (lab.ledger / "events.jsonl").write_text("bad record\n")
        bad = lab.run("cos", "report", "--all")
        self.assertEqual(bad.returncode, 1)
        self.assertIn("malformed line 1", bad.stderr)
        lab.stub("claude", 'sys.exit("unexpected model call")')
        bad = lab.run("cos", "teammate", "ask", "rsi", "sweep")
        self.assertEqual(bad.returncode, 1)
        self.assertIn("malformed line 1", bad.stderr)
        self.assertEqual(lab.calls("claude"), [])
