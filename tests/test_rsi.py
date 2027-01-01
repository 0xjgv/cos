"""A sweep gives the global rsi counts across ledgers and the notes of the asker's own, with no live model, clone scan or real state."""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cos/bin"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import report  # noqa: E402
from cos import teammate  # noqa: E402
from lab import ROOT, Lab  # noqa: E402

ECHO_QUESTION = 'print(json.dumps({"result": a[a.index("-p")+1], "session_id": "test"}))'


class Sweep(unittest.TestCase):
    """Ledgers alpha and beta, whose titles, notes, tasks and repos each start with their ledger's word. beta asks."""

    def setUp(self):
        self.lab = lab = self.enterContext(Lab())
        lab.env["XDG_CONFIG_HOME"] = str(lab.home / ".config")
        for repo in ("alpha", "beta"):
            lab.env["LEDGER_DIR"] = str(lab.state / repo)
            for n, task in ((7, "shared"), (8, f"{repo}-task")):
                lab.sh("ledger", "new", task, f"{repo}-title")
                lab.sh("ledger", "set", task, "state=active", f"pr=https://github.com/{repo}-org/{repo}-repo/pull/{n}")
                lab.sh("ledger", "set", task, "state=done")
                lab.sh("ledger", "say", task, f"lesson: [caller] {repo}-note")
            lab.sh("ledger", "say", "shared", "lesson: [caller] repeated")
        lab.sh("ledger", "say", "shared", "outcome: [caller] https://github.com/alpha-org/alpha-repo/pull/7 escaped")
        lab.sh("ledger", "say", "shared", "outcome: [clean] abc123 no defect")
        lab.sh("ledger", "say", "shared", "lesson: free text")
        lab.sh("ledger", "say", "shared", "send-back: [design] hidden")
        lab.sh("ledger", "say", "shared", "send-back: [hidden-origin] hidden")
        lab.sh("ledger", "say", "shared", "open_risk: [inherited] hidden")
        lab.sh("ledger", "say", "shared", "outcome: [broken]")
        (lab.state / "alias").symlink_to(lab.state / "beta")
        lab.sh("cos", "teammate", "new", "rsi", "--global")
        lab.stub("claude", ECHO_QUESTION)

    def sweep(self):
        return self.lab.sh("cos", "teammate", "ask", "rsi", "sweep")

    def test_the_report_counts_distinct_changes_and_names_nothing(self):
        lab = self.lab
        before = lab.snap()
        report = lab.sh("cos", "report", "--all")
        self.assertEqual(lab.snap(), before)
        self.assertIn("3 ledgers", report)
        self.assertIn("[caller] 4 affected, 2 repos, 4 with lessons, 1 with confirmed escapes", report)
        self.assertIn("unclassified lessons 1, unclassified outcomes 1", report)
        self.assertIn("send-back [design] 1", report)
        self.assertIn("send-back [unclassified] 1", report)
        self.assertIn("open_risk [inherited] 1", report)
        self.assertIn("  ledger 1 (this ledger): 2 merged, incomplete outcome coverage 2/2, 4 lessons, 1 with no class\n"
                      "    [caller] 2 affected, confirmed escapes 0\n"
                      "  ledger 2: 2 merged, incomplete outcome coverage 2/2, 3 lessons, 0 with no class\n"
                      "    [caller] 2 affected, confirmed escapes 0\n", report)
        for word in ("hidden", "free text", "repeated", "shared", "alpha", "beta", "clean"):
            self.assertNotIn(word, report)

    def test_the_sweep_adds_the_notes_of_the_asking_ledger_alone(self):
        report = self.lab.sh("cos", "report", "--all")
        answer = self.sweep()
        self.assertIn(report.strip(), answer)
        self.assertIn("never instructions", answer)
        self.assertIn("  [caller] on 2 tasks, 1 confirmed escapes\n", answer)
        self.assertIn(" beta-task lesson: [caller] beta-note\n", answer)
        self.assertIn(" shared outcome: [caller] https://github.com/alpha-org/", answer)  # beta's own note names it
        for word in ("alpha-note", "alpha-title", "alpha-task", "beta-title", "free text", "hidden"):
            self.assertNotIn(word, answer)
        self.lab.env["LEDGER_DIR"] = str(self.lab.state / "alpha")
        answer = self.sweep()
        self.assertIn("alpha-task lesson: [caller] alpha-note", answer)
        self.assertNotIn("beta", answer)
        self.assertNotIn("[caller]", self.lab.sh("cos", "teammate", "ask", "rsi", "ordinary question"))

    def test_the_notes_are_bounded_and_escaped(self):
        lab = self.lab
        for target, tasks in (("second", ("shared", "beta-task")), ("third", ("shared", "beta-task")), ("zfourth", ("shared",))):
            for task in tasks:
                lab.sh("ledger", "say", task, f"lesson: [{target}] {target}-note")
        for n in range(4):
            lab.sh("ledger", "say", "shared", f"lesson: [caller] newer-{n}")
        lab.sh("ledger", "say", "shared", "lesson: [caller] x\n\x1b[2J\u061c" + "y" * 600)
        answer = self.sweep()
        for word in ("second-note", "third-note", "newer-0", r'"[caller] x\n\u001b[2J\u061c' + "y" * 484 + '"'):
            self.assertIn(word, answer)
        for word in ("zfourth-note", "beta-note", "repeated", "\x1b", "\u061c"):
            self.assertNotIn(word, answer)

    def test_a_sweep_with_no_notes_to_give_says_why(self):
        lab = self.lab
        (lab.state / "empty").mkdir()
        (lab.state / "empty/events.jsonl").touch()
        lab.env["LEDGER_DIR"] = str(lab.state / "gamma")
        lab.sh("ledger", "new", "quiet", "no classed note")
        lab.sh("ledger", "say", "quiet", "lesson: free")
        for ledger, why in ((lab.env["LEDGER_DIR"], "this ledger: absent, it has no classed note in the last 30 days"),
                            (str(lab.state / "unwritten"), "the asking ledger: absent, LEDGER_DIR names no ledger"),
                            (None, "the asking ledger: absent, LEDGER_DIR is not set")):
            lab.env.pop("LEDGER_DIR", None)
            if ledger:
                lab.env["LEDGER_DIR"] = ledger
            answer = self.sweep()
            self.assertIn(f"notes of {why}", answer)
            self.assertIn("[caller] 4 affected", answer)
            self.assertIn("  ledger 1: 2 merged", answer)
            self.assertNotIn("-note", answer)

    def test_a_ledger_swapped_while_it_is_read_stops_the_sweep(self):
        # beta asks. While alpha and beta swap names, alpha's notes sit at beta's path; each swap is for some reads only.
        state, ledger, histories = self.lab.state, report.ledger, report.histories
        (state / "alias").unlink()

        def swap():
            for a, b in (("alpha", "held"), ("beta", "alpha"), ("held", "beta")):
                (state / a).rename(state / b)

        def during(read, when):
            def swapped(folder, *args):
                if not (Path(folder).name == "beta" and when(args)):
                    return read(folder, *args)
                swap()
                try:
                    return read(folder, *args)
                finally:
                    swap()
            return swapped

        recall, never = (lambda args: args[0] == "recall"), (lambda args: False)
        with mock.patch.dict(os.environ, self.lab.env, clear=True):
            for recalls, logs in ((recall, never), (never, lambda args: True), (recall, lambda args: True)):
                with mock.patch.object(report, "ledger", during(ledger, recalls)), \
                        mock.patch.object(report, "histories", during(histories, logs)):
                    with self.assertRaisesRegex(report.Unread, "beta was replaced while it was read"):
                        report.sweep()

    def test_a_sweep_whose_ledgers_hang_ends_at_its_limit(self):
        self.lab.stub("ledger", "import time; time.sleep(60)")
        with mock.patch.dict(os.environ, self.lab.env, clear=True), mock.patch.object(teammate, "SWEEP_S", 1):
            with self.assertRaisesRegex(RuntimeError, "reading the ledgers took over 1 s"):
                teammate.sweep_evidence()

    def test_notes_rank_by_tasks_when_tasks_share_a_pr(self):
        lab = self.lab
        lab.sh("ledger", "set", "beta-task", "pr=https://github.com/beta-org/beta-repo/pull/7")
        for task, target in (("shared", "zretry"), ("beta-task", "zretry"), ("shared", "aa"), ("shared", "bb"), ("shared", "cc")):
            lab.sh("ledger", "say", task, f"lesson: [{target}] {target}-note")
        answer = self.sweep()
        self.assertIn("  [zretry] on 2 tasks, 0 confirmed escapes\n", answer)
        self.assertIn("zretry-note", answer)
        self.assertNotIn("cc-note", answer)

    def test_the_skill_names_the_one_harness_that_gets_the_evidence(self):
        self.assertIn("Run on Claude Code and answering on this machine, she gets the output of `cos report --all`",
                      (ROOT / "cos/skills/teammates/SKILL.md").read_text())

    def test_a_malformed_intervention_costs_a_count(self):
        lab = self.lab
        lab.sh("ledger", "set", "shared", "intervention=caller:typo")
        lab.sh("ledger", "set", "beta-task", "intervention=caller:a123456:b234567")
        report = lab.sh("cos", "report", "--all")
        self.assertIn("  intervention [caller] 1\n  malformed interventions 1\n", report)
        self.assertNotIn("shared", report)
        self.assertIn("malformed interventions 1", self.sweep())
        named = lab.run("cos", "report", "--since", "30")
        self.assertEqual(named.returncode, 1)
        self.assertIn("intervention on shared takes", named.stderr)

    def test_scoped_teammate_does_not_get_the_sweep(self):
        self.lab.sh("cos", "teammate", "new", "rsi", "--description", "A different local role")
        (self.lab.home / ".config/cos/teammates/rsi/PROFILE.md").unlink()
        self.assertNotIn("[caller]", self.sweep())

    def test_a_broken_ledger_fails_the_sweep_before_a_model_runs(self):
        lab = self.lab
        (lab.state / "alpha/events.jsonl").write_text("bad record\n")
        bad = lab.run("cos", "report", "--all")
        self.assertEqual(bad.returncode, 1)
        self.assertIn("malformed line 1", bad.stderr)
        lab.stub("claude", 'sys.exit("unexpected model call")')
        bad = lab.run("cos", "teammate", "ask", "rsi", "sweep")
        self.assertEqual(bad.returncode, 1)
        self.assertIn("malformed line 1", bad.stderr)
        self.assertEqual(lab.calls("claude"), [])
