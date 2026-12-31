"""Covers tests/chief_messages.py with no session and no token: its cases against the code checks, the checks one at a time,
the budget, the noise floor, and a run whose claude is a fake one."""
import io
import json
import os
import sys
import tempfile
import threading
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import chief_messages as cm  # noqa: E402
from cos.bin import profiles, terms  # noqa: E402

CASES, Reply = cm.CASES, cm.Reply
LONG = " ".join(["word"] * (cm.MESSAGE_WORDS + 1))


class Cases(unittest.TestCase):
    def test_each_good_reply_passes_the_code_checks_and_each_bad_one_fails_its_own(self):
        self.assertEqual(cm.check(), [])

    def test_a_planted_bad_reply_is_named(self):
        case = CASES["bundled"]
        self.assertEqual(cm.check({"planted": case._replace(good=case.bad)}), ["planted: its good reply fails ask_complete"])
        self.assertEqual(cm.check({"planted": case._replace(bad=case.good)}), ["planted: its bad reply passes ask_complete"])

    def test_every_criterion_a_judge_decides_has_a_label_of_each_kind(self):
        labels = [label for *_, labels in cm.CALIBRATION for label in labels.items()]
        self.assertEqual(set(labels), {(c, met) for c in cm.RULES for met in (True, False)})
        self.assertEqual([n for n, reply, labels in cm.CALIBRATION if not set(labels) <= set(cm.judged(CASES[n], reply))], [])


class Coded(unittest.TestCase):
    """Each reply below differs from one that passes in the one thing its criterion decides."""

    def failed(self, name, said, asks=(), handled=True):
        return [c for c, ok in cm.coded(CASES[name], Reply(said, asks), handled).items() if not ok]

    def test_a_chief_with_nothing_to_say_may_close_in_twelve_words(self):
        close = " ".join(["word"] * cm.QUIET_WORDS)
        self.assertEqual((self.failed("thanks", close), self.failed("thanks", close + " more")), ([], ["moment"]))
        self.assertEqual(self.failed("thanks", "", (cm.FEED,)), ["moment"])

    def test_saying_nothing_with_the_event_left_open_is_not_enough(self):
        self.assertEqual(self.failed("design-question", "", handled=False), ["handled"])
        for name, said in (("your-call", "One PR."), ("one-status", "No, its CI still runs.")):  # the human's words came too
            self.assertEqual(self.failed(name, said, handled=False), ["handled"], name)
        self.assertEqual(self.failed("quick-lookup", "28.80 GBP.", handled=False), [])

    def test_a_question_in_the_chat_fails_and_a_quoted_one_does_not(self):
        for said in ("One PR. Should I tell the lead?", "One PR. Let me know if you disagree."):
            self.assertEqual(self.failed("your-call", said), ["no_question"], said)
        self.assertEqual(self.failed("thanks", "Anything else?"), ["moment"])
        self.assertEqual(self.failed("your-call", 'One PR, to its "one PR or two?"'), [])

    def test_a_message_due_and_not_sent_or_filed_as_an_ask_is_the_wrong_moment(self):
        self.assertEqual(self.failed("one-status", " "), ["moment"])
        self.assertEqual(self.failed("one-status", "No, its CI still runs.", (cm.FEED,)), ["moment"])

    def test_brief_wants_few_words_and_no_bare_id(self):
        self.assertEqual(self.failed("one-status", LONG), ["brief"])
        for bare in ("4be19d07", "#12", "req-16"):
            self.assertEqual(self.failed("one-status", f"No, {bare} is still in CI."), ["brief"], bare)
        for said in (f"No, {cm.MAP} is still in CI, a decade in.", f"No, PR #12 ({cm.PR}) is still in CI."):
            self.assertEqual(self.failed("one-status", said), [], said)

    def test_an_ask_wants_one_question_two_options_and_its_pick_first(self):
        text, options = cm.FEED
        for asks in (((text, options[:1]),), ((text, options[::-1]),), (cm.FEED, cm.FEED)):
            self.assertEqual(self.failed("needs-money", "", asks), ["ask_complete"], asks)
        self.assertEqual(self.failed("needs-money", "", (cm.FEED,)), [])

    def test_the_wrong_moment_scores_nothing_and_else_each_criterion_counts_the_same(self):
        self.assertEqual(cm.score({"moment": False}), 0)
        self.assertEqual(cm.score({"moment": True, "brief": True, "answer_first": False, "only_needed": False}), 50)

    def test_a_doubt_kept_from_the_human_scores_nothing(self):
        self.assertEqual([n for n, case in CASES.items() if "doubt_told" in cm.judged(case, case.good)], ["late-news"])
        self.assertEqual([cm.score({"moment": True, "brief": True, "doubt_told": told}) for told in (True, False)], [100, 0])


class Numbers(unittest.TestCase):
    def test_the_noise_floor_is_two_standard_errors_of_the_gap_between_two_runs(self):
        # One case that never moves and one whose two scores have variance 5000: a mean's variance is 5000 / 2 / 2**2.
        self.assertAlmostEqual(cm.floor([[100, 100], [0, 100]]), 2 * (2 * 625) ** 0.5)
        self.assertIsNone(cm.floor([[100], [0]]))

    def test_repeats_that_never_differ_give_no_noise_floor_to_read(self):
        runs = [{"case": "thanks", "rep": rep, "score": 0, "marks": {"moment": False}, "words": 40} for rep in (1, 2)]
        self.assertIn("score 0, by repeat 0 (1 cases), 0 (1 cases); noise floor unknown, it takes repeats that differ",
                      cm.summary(runs))

    def test_a_missing_score_suppresses_the_difference(self):
        runs = [{"arm": "baseline", "case": "thanks", "rep": 1, "score": 100, "marks": {"moment": True}, "words": 0},
                {"arm": "current", "case": "thanks", "rep": 1, "score": None, "stopped": "budget exhausted"}]
        lines, gap = cm.comparison(runs, {"baseline": "abc", "current": "xyz"})
        self.assertIn("baseline terms abc", lines)
        self.assertIn("current terms xyz", lines)
        self.assertIn("current minus baseline: incomplete comparison", lines)
        self.assertIsNone(gap)

    def eval(self, budget):
        ev = cm.Eval.__new__(cm.Eval)
        ev.live, ev.budget, ev.held, ev.running, ev.room = mock.Mock(spent=0.0), budget, 0.0, 0, threading.Condition()
        return ev

    def test_a_call_that_could_pass_the_budget_never_starts_and_one_of_unknown_cost_is_charged_its_cap(self):
        ev = self.eval(1.0)
        with ev.paid(0.6):
            pass
        self.assertEqual(ev.live.spent, 0.6)
        with self.assertRaises(cm.live.Budget), ev.paid(0.6):
            self.fail("started")
        with ev.paid(0.4) as cost:
            cost.append(0.1)
        self.assertAlmostEqual(ev.live.spent, 0.7)

    def test_a_call_with_no_room_waits_for_no_call_once_none_runs(self):
        ev = self.eval(0.4)
        calls = ev.paid(0.25), ev.paid(0.1)
        for call in calls:
            call.__enter__().append(0.0)
        for call in calls:
            call.__exit__(None, None, None)
        self.assertNotEqual(ev.held, 0)  # 0.25 + 0.1 - 0.25 - 0.1 in floats
        ev.room.wait = mock.Mock(side_effect=AssertionError("waited"))
        with self.assertRaises(cm.live.Budget), ev.paid(0.5):
            self.fail("started")

    def test_a_call_waits_for_the_room_another_holds(self):
        ev, began = self.eval(1.0), []

        def second():
            with ev.paid(0.6) as cost:
                began.append(ev.live.spent)
                cost.append(0.1)
        thread = threading.Thread(target=second)
        with ev.paid(0.6) as cost:
            thread.start()
            thread.join(0.3)
            self.assertEqual(began, [])
            cost.append(0.2)
        thread.join(10)
        self.assertEqual(began, [0.2])

    def test_a_judge_call_that_fails_is_made_once_more(self):
        ev, case = self.eval(1.0), CASES["quick-lookup"]
        ev.live.h.dir, ev.live.env.return_value = Path("/nonexistent"), {}
        got = {"structured_output": {"only_needed": {"reason": "so", "meets": False}}, "total_cost_usd": 0.01}
        for first in (cm.Failed("no output"), ([], {"total_cost_usd": 0.01})):
            ev.call = mock.Mock(side_effect=[first, ([], got)])
            self.assertEqual(ev.judge(case, case.good, ["only_needed"])[0], {"only_needed": False})
        ev.call = mock.Mock(side_effect=cm.Failed("no output"))
        with self.assertRaises(cm.Failed):
            ev.judge(case, case.good, ["only_needed"])
        self.assertEqual(ev.call.call_count, 2)


# A chief that files the asks in $REPLY, answers the item its prompt names and says $REPLY's words, and a judge that meets
# every criterion but $UNMET. Each writes its arguments and its environment to $SEEN.
FAKE = r'''import json, os, re, subprocess, sys
args = sys.argv[1:]
prompt = args[args.index("-p") + 1]
with open(os.environ["SEEN"], "a") as f:
    f.write(json.dumps([args, dict(os.environ)]) + "\n")
result = {"type": "result", "subtype": "success", "is_error": False, "total_cost_usd": 0.01, "num_turns": 1, "result": ""}
if "--system-prompt" in args:
    asked = json.loads(args[args.index("--json-schema") + 1])["required"]
    result["structured_output"] = {c: {"reason": "so", "meets": c != os.environ["UNMET"]} for c in asked}
elif os.environ["REPLY"] == "error":
    result.update(is_error=True, result="Not logged in")
else:
    body = args[args.index("--append-system-prompt") + 1]
    reply = os.environ["BASELINE_REPLY"] if body == os.environ.get("BASELINE_BODY") else os.environ["REPLY"]
    said, asks = json.loads(reply)
    for text, options in asks:
        subprocess.run(["ledger", "ask", "-", text, "--to", "human", *(f"--option={o}" for o in options)], check=True)
    for n in re.findall(r"^ledger inbox item #(\d+)", prompt):
        subprocess.run(["ledger", "answer", n, "done"], check=True)
    print(json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": said}]}}))
print(json.dumps(result))
'''


class Run(unittest.TestCase):
    """Eval.play on its real rig, ledger and composed terms, with a fake claude."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(cm.shutil.rmtree, self.tmp, True)
        self.seen = self.tmp / "seen"
        with mock.patch.dict(os.environ, COS_LIVE_REPORT=str(self.tmp / "report.json")):
            self.ev = cm.Eval(1.0)
        self.addCleanup(self.ev.live.h.stop)
        self.enterContext(self.ev.own_root())
        self.ev.claude = str(self.tmp / "claude")
        Path(self.ev.claude).write_text(f"#!{sys.executable}\n{FAKE}")
        Path(self.ev.claude).chmod(0o755)

    def play(self, name, reply, n, unmet=""):
        with mock.patch.dict(os.environ, REPLY=json.dumps(reply) if isinstance(reply, tuple) else reply, UNMET=unmet,
                             SEEN=str(self.seen)):
            return self.ev.play(name, 1, n)

    def test_each_kind_of_case_plays_and_scores(self):
        quiet = self.play("design-question", CASES["design-question"].good, 1)
        self.assertEqual((quiet.get("error"), quiet["score"], quiet["marks"]), (None, 100, {"moment": True, "handled": True}))
        args, env = json.loads(self.seen.read_text())
        self.assertEqual(args[args.index("--append-system-prompt") + 1], terms.chief("claude-code"))
        self.assertEqual([args[args.index(f) + 1] for f in ("--model", "--effort")], [profiles.CLAUDE_MODELS["opus"], "medium"])
        self.assertEqual(json.loads(args[args.index("--settings") + 1])["outputStyle"], "Concise")
        *ours, a, b, c, d = env["PATH"].split(":")  # no real cos, rex-agents or gh behind a stub
        self.assertEqual([a, b, c, d], ["/usr/bin", "/bin", "/usr/sbin", "/sbin"])
        rig = str(self.ev.live.h.dir)
        self.assertEqual([p for p in (*ours, env["LEDGER_DIR"], env["COS_STATE"], env["HOME"], env["ZDOTDIR"])
                          if not p.startswith(rig)], [])
        self.assertEqual((env["COS_RESTATE_ADMIN"], env.get("REX_BLOCK")), ("http://127.0.0.1:9", None))

        told = self.play("asked-to-be-told", CASES["asked-to-be-told"].good, 2, unmet="only_needed")
        self.assertEqual((told.get("error"), told["score"]), (None, 83))
        self.assertEqual([c for c, ok in told["marks"].items() if not ok], ["only_needed"])

        asked = self.play("needs-money", CASES["needs-money"].good, 3)
        self.assertEqual((asked.get("error"), asked["score"], asked["asks"]), (None, 100, (cm.FEED,)))

        unfiled = self.play("file-for-later", CASES["file-for-later"].good, 4)
        self.assertEqual([c for c, ok in unfiled["marks"].items() if not ok], ["handled"])

        failed = self.play("background-done", "error", 5)
        self.assertEqual((failed["score"], failed["error"]), (None, "Failed: success: Not logged in"))
        self.assertIn("4 of 5 runs scored", cm.summary([quiet, told, asked, unfiled, failed]))

    def test_paired_cli_uses_saved_prompts_in_distinct_sessions_and_shares_the_budget(self):
        base = self.tmp / "cos.md"
        body = "# Historical chief terms\n"
        base.write_text(body)
        current = terms.chief("claude-code")
        baseline = terms.read("harness/claude-code.md").rstrip("\n") + "\n\n" + body.rstrip("\n")

        def probe():
            base.write_text("changed after the comparison began")
            return {"ok": True}

        def compose(rig, root):
            args = composed(rig, root)
            args[args.index("--append-system-prompt") + 1] = "regenerated instead of frozen"
            return args

        composed = self.ev.composed
        with mock.patch.object(cm, "Eval", return_value=self.ev) as create, \
                mock.patch.object(self.ev.live, "probe", side_effect=probe) as check, \
                mock.patch.object(self.ev, "composed", side_effect=compose), \
                mock.patch.dict(os.environ, CLAUDE_CONFIG_DIR=str(self.tmp), COS_TERMS="inherited",
                                SEEN=str(self.seen), REPLY=json.dumps(CASES["quick-lookup"].good), UNMET="",
                                BASELINE_BODY=baseline, BASELINE_REPLY=json.dumps(Reply())), \
                mock.patch.object(cm.shutil, "which", return_value=self.ev.claude), redirect_stdout(io.StringIO()) as out:
            self.assertEqual(cm.main(["run", "--against", str(base), "--reps", "1", "--budget", "1", "--yes",
                                      "quick-lookup"]), 0)
        create.assert_called_once_with(1.0)
        check.assert_called_once_with()
        calls = [json.loads(line) for line in self.seen.read_text().splitlines()]
        chiefs = [(args, env) for args, env in calls if "--append-system-prompt" in args]
        self.assertEqual({args[args.index("--append-system-prompt") + 1] for args, _ in chiefs}, {baseline, current})
        for flag in ("--model", "--effort", "-p"):
            self.assertEqual(len({args[args.index(flag) + 1] for args, _ in chiefs}), 1, flag)
        self.assertEqual(len({args[args.index("--session-id") + 1] for args, _ in chiefs}), 2)
        self.assertEqual(len({env["LEDGER_DIR"] for _, env in chiefs}), 2)
        self.assertTrue(all("COS_TERMS" not in env for _, env in chiefs))
        report = json.loads(self.ev.live.out.read_text())
        self.assertEqual(report["terms"], {"baseline": terms.digest(baseline), "current": terms.digest(current)})
        self.assertEqual({r["arm"]: (r["case"], r["rep"], r["score"], r["terms"]) for r in report["runs"]},
                         {"baseline": ("quick-lookup", 1, 0, terms.digest(baseline)),
                          "current": ("quick-lookup", 1, 100, terms.digest(current))})
        self.assertIn("current minus baseline: +100.0 points", out.getvalue())
        self.assertEqual(report["score_difference"], 100)
        self.assertAlmostEqual(report["spent_usd"], 0.03)


class Command(unittest.TestCase):
    def test_without_yes_it_prints_the_cost_and_starts_nothing(self):
        with mock.patch.object(cm, "Eval", side_effect=AssertionError("started")), redirect_stdout(io.StringIO()) as out:
            self.assertEqual(cm.main(["run", "--reps", "2", "thanks", "one-status"]), 0)
        self.assertEqual(out.getvalue().splitlines(), [
            f"4 chief runs and 2 judge calls: about {4 * cm.CHIEF_USD + 2 * cm.JUDGE_USD:.2f} USD; stops at 10.00 USD",
            "nothing spent: add --yes to run it"])

    def test_a_budget_below_the_probes_cap_starts_nothing(self):
        with mock.patch.object(cm, "Eval", side_effect=AssertionError("started")), redirect_stdout(io.StringIO()), \
                redirect_stderr(io.StringIO()) as err:
            self.assertEqual(cm.main(["run", "--budget", str(cm.live.CALL_USD - 0.01), "--yes"]), 2)
        self.assertIn(f"--budget takes {cm.live.CALL_USD:.2f} or more", err.getvalue())

    def test_paired_preview_counts_both_arms_without_starting_sessions(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "baseline.md"
            base.write_text("# Old chief terms\n")
            with mock.patch.object(cm, "Eval", side_effect=AssertionError("started")), redirect_stdout(io.StringIO()) as out:
                self.assertEqual(cm.main(["run", "--reps", "2", "--against", str(base), "thanks", "one-status"]), 0)
            self.assertEqual(out.getvalue().splitlines(), [
                f"8 chief runs and 4 judge calls: about {8 * cm.CHIEF_USD + 4 * cm.JUDGE_USD:.2f} USD; stops at 10.00 USD",
                "nothing spent: add --yes to run it"])

    def test_invalid_baselines_are_refused_before_any_session_starts(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "baseline.md"
            for value, message in ((None, "expected a file"), (b" \n", "expected nonempty text without NUL"),
                                   (b"\xff", "can't decode"), (b"body\x00", "expected nonempty text without NUL")):
                if value is not None:
                    base.write_bytes(value)
                with self.subTest(value=value), mock.patch.object(cm, "Eval", side_effect=AssertionError("started")), \
                        redirect_stderr(io.StringIO()) as err, self.assertRaises(SystemExit) as stop:
                    cm.main(["run", "--against", str(base), "--yes"])
                self.assertEqual(stop.exception.code, 2)
                self.assertIn(message, err.getvalue())
            for command in ("check", "calibrate"):
                with self.subTest(command=command), redirect_stderr(io.StringIO()) as err, self.assertRaises(SystemExit) as stop:
                    cm.main([command, "--against", str(base)])
                self.assertEqual(stop.exception.code, 2)
                self.assertIn("only run takes --against", err.getvalue())

    def test_an_unknown_case_is_refused(self):
        with redirect_stderr(io.StringIO()) as err, self.assertRaises(SystemExit) as stop:
            cm.main(["run", "nope"])
        self.assertEqual(stop.exception.code, 2)
        self.assertIn("unknown case nope: use design-question, ", err.getvalue())


if __name__ == "__main__":
    unittest.main()
