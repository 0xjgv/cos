"""The suggestion box: ideas filed with `cos flag --idea`, triaged by `cos distill` (cos/bin/ideas.py). Each test runs a
copy of the package whose review_queue.py is a stub (the queue read), over temp ledgers written by the real ledger, with
the distill session, teammates, notices and GitHub stubbed."""
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
QUEUE = """import json, os, sys
if __name__ == "__main__":
    stub = os.environ["STUB"]
    with open(f"{stub}/queue.log", "a") as log:
        log.write(" ".join(sys.argv[1:]) + "\\n")
    print(open(f"{stub}/queue.json").read() if os.path.exists(f"{stub}/queue.json") else "[]")
    sys.exit(int(open(f"{stub}/queue-exit").read()) if os.path.exists(f"{stub}/queue-exit") else 0)
"""
CLAUDE = """#!/bin/sh
echo ran >>"$STUB/claude.log"
causes=$(printf '%s\\n' "$@" | sed -n 's/^Causes: //p')
ideas=$(printf '%s\\n' "$@" | sed -n 's/^Ideas: //p')
cp "$ideas" "$STUB/ideas.seen"
[ -f "$STUB/causes" ] && cp "$STUB/causes" "$causes"
exit "$(cat "$STUB/claude-exit" 2>/dev/null || echo 0)"
"""


def stub(folder, name, body):
    path = Path(folder) / name
    path.write_text(body)
    path.chmod(0o755)


class IdeasTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="cos ideas ")
        self.addCleanup(folder.cleanup)
        t = self.tmp = Path(folder.name).resolve()
        self.pkg = t / "pkg"
        shutil.copytree(ROOT / "cos", self.pkg / "cos", ignore=shutil.ignore_patterns("__pycache__"))
        (self.pkg / "cos/bin/review_queue.py").write_text(QUEUE)
        bin_ = t / "bin"
        bin_.mkdir()
        stub(bin_, "ledger", f"#!/bin/sh\nPYTHONPATH={shlex.quote(str(self.pkg))} exec {shlex.quote(sys.executable)} -c "
                             f"'import sys; from cos.ledger.cli import main; sys.exit(main())' \"$@\"\n")
        stub(bin_, "claude", CLAUDE)
        stub(bin_, "cos", '#!/bin/sh\n[ "$1 $2" = "teammates --report" ] && exit 0\nexit 2\n')
        for name in ("osascript", "gh", "rex-agents"):
            stub(bin_, name, "#!/bin/sh\nexit 1\n")
        self.state = t / "state"
        for name in ("cos-x", "cos-a", "cos-b"):
            (self.state / name).mkdir(parents=True)
            (self.state / name / "events.jsonl").write_text("")
        (t / "home").mkdir()
        (t / "src").mkdir()
        for name in ("one.log", "two.log"):
            (t / name).write_text("boom\n")
        self.env = {k: v for k, v in os.environ.items() if k not in (
            "LEDGER_DIR", "LEDGER_AS", "COS_ROLE", "COS_QUEUE_MAX", "CLAUDECODE", "CLAUDE_CODE_SESSION_ID",
            "CODEX_THREAD_ID", "ANTIGRAVITY_CONVERSATION_ID")}
        self.env.update(PATH=f"{bin_}:{os.environ['PATH']}", COS_STATE=str(self.state), STUB=str(t),
                        HOME=str(t / "home"), XDG_STATE_HOME=str(t / "xdg"), COS_SRC=str(t / "src"),
                        REASON_NETWORK=str(t / "no-reason"), GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1")

    def idea(self, source, text, *args):
        """Files an idea for cos-x from source, <ledger>/<task>: its seq."""
        ledger, task = source.split("/")
        code = (f"import sys; sys.path.insert(0, {str(self.pkg)!r}); from cos import cli; "
                f"sys.exit(cli.main({['flag', 'cos-x', text, '--idea', *args]!r}))")
        got = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=self.tmp,
                             env=dict(self.env, LEDGER_DIR=str(self.state / ledger), LEDGER_AS=task))
        self.assertEqual((got.returncode, got.stderr), (0, ""))
        return int(re.match(r"filed idea #(\d+) in cos-x;", got.stdout)[1])

    def ledger(self, ledger, *args):
        got = subprocess.run(["ledger", *args], capture_output=True, text=True,
                             env=dict(self.env, LEDGER_DIR=str(self.state / ledger)))
        self.assertEqual(got.returncode, 0, got.stderr)
        return got.stdout

    def items(self, ledger):
        """ledger's open items."""
        return json.loads(self.ledger(ledger, "inbox", "--all", "--json"))

    def item(self, n, ledger="cos-x"):
        """(item #n's status, its answer)."""
        got = json.loads(self.ledger(ledger, "show", f"#{n}", "--json"))
        return got["status"], got["answer"]

    def asks(self):
        """cos-x's open asks to the human, by key."""
        return {i["key"]: i for i in self.items("cos-x") if i["to"] == "human"}

    def decide(self, n, answer):
        """The human's answer to ask #n, as cos decide writes it."""
        self.ledger("cos-x", "answer", str(n), answer, "--as", "human")

    def outcomes(self, *rows):
        (self.state / "distill").mkdir(exist_ok=True)
        with open(self.state / "distill/outcomes.jsonl", "a") as f:
            f.writelines(json.dumps({"v": 1, "at": "2026-01-01T00:00:00Z", **r}) + "\n" for r in rows)

    def cause(self, seq, cause):
        """What the session's causes line records for idea seq."""
        self.outcomes({"kind": "idea", "ledger": "cos-x", "seq": seq, "cause": cause})

    def filed_at(self, at):
        """Every event in cos-x's ledger so far, ideas included, dated at."""
        events = self.state / "cos-x/events.jsonl"
        events.write_text("".join(json.dumps(dict(json.loads(line), at=at)) + "\n"
                                  for line in events.read_text().splitlines()))

    def queue(self, items, exit_code=0):
        """cos queue --json prints items, a count of items or its output as is, and exits exit_code."""
        (self.tmp / "queue.json").write_text(json.dumps([{"id": f"q{n}"} for n in range(items)])
                                             if isinstance(items, int) else items)
        (self.tmp / "queue-exit").write_text(str(exit_code))

    def distill(self, *args, env=None, code=0):
        got = subprocess.run([sys.executable, str(self.pkg / "cos/bin/distill.py"), *args], capture_output=True,
                             text=True, cwd=self.tmp, env=dict(self.env, **(env or {})))
        self.assertEqual(got.returncode, code, got.stdout + got.stderr)
        return got.stdout

    def report(self, name="suggestions.md"):
        [path] = (self.state / "distill").glob(f"????-??-??.{name}")
        return path.read_text()

    def test_two_ideas_with_one_cause_fold_into_one_row_counting_two_sources(self):
        a = self.idea("cos-a/lead-1", "cache the board", "--problem", "board took 9s")
        b = self.idea("cos-b/driver", "memoize board reads", "--evidence", "one.log")
        c = self.idea("cos-a/lead-1", "split the queue page", "--problem", "the page is slow")
        (self.tmp / "causes").write_text("".join(json.dumps({"ledger": "cos-x", "seq": n, "cause": cause}) + "\n"
                                                 for n, cause in ((a, "slow-board"), (b, "slow-board"),
                                                                  (c, "queue-page"))))
        self.assertEqual(self.distill(), "no changes\n")
        # An empty week runs the session for the ideas with no cause, and hands it every idea.
        self.assertEqual((self.tmp / "claude.log").read_text(), "ran\n")
        seen = [json.loads(line) for line in (self.tmp / "ideas.seen").read_text().splitlines()]
        self.assertEqual([(i["seq"], i["source"], i["status"], i["cause"]) for i in seen],
                         [(a, "cos-a/lead-1", "open", None), (b, "cos-b/driver", "open", None),
                          (c, "cos-a/lead-1", "open", None)])
        self.assertEqual(seen[1]["evidence"], [str(self.tmp / "one.log")])
        asks = self.asks()
        self.assertEqual(sorted(asks), ["idea-ask:cos-x:queue-page", "idea-ask:cos-x:slow-board"])
        board = asks["idea-ask:cos-x:slow-board"]
        self.assertEqual(board["text"].splitlines()[0], "Suggestion box, cos-x (slow-board): build it? 2 sources, "
                                                         "0 tasks with lessons on its cause.")
        self.assertIn(f"#{a} ", board["text"])
        self.assertIn(f"#{b} ", board["text"])
        self.assertEqual([o.split(":")[0] for o in board["options"]], ["build", "later", "drop"])
        self.assertEqual((board["from"], board["task"]), ("driver", None))
        open_rows = self.report().split("## Open, ranked")[1].split("## Decided")[0]
        self.assertRegex(open_rows, r"^\s*1\. cos-x slow-board: asked \(ask #\d+\); 2 sources")
        self.assertIn("2. cos-x queue-page", open_rows)
        self.assertIn(".suggestions.md", self.report("md"))
        # The next run asks nothing again, and starts no session: every idea has its cause.
        self.assertTrue(self.distill().startswith("distill: no closed tasks since "))
        self.assertEqual((len(self.asks()), (self.tmp / "claude.log").read_text()), (2, "ran\n"))

    def test_an_idea_with_no_cause_filed_before_the_window_starts_no_session(self):
        n = self.idea("cos-a/lead-1", "cache the board", "--problem", "board took 9s")
        self.filed_at("2020-01-01T00:00:00Z")
        self.assertTrue(self.distill().startswith("distill: no closed tasks since "))
        self.assertFalse((self.tmp / "claude.log").exists())
        # The triage still reads it, a row of its own.
        self.assertEqual(list(self.asks()), [f"idea-ask:cos-x:idea-{n}"])

    def test_distill_records_an_ideas_cause_and_refuses_a_line_naming_no_idea(self):
        n = self.idea("cos-a/lead-1", "cache the board", "--problem", "board took 9s")
        flagged = json.loads(self.ledger("cos-x", "ask", "-", "FLAG from cos-a/lead-1 (-) in /r @ - -: it breaks",
                                         "--as", "flag", "--json"))["seq"]
        (self.tmp / "causes").write_text("".join(json.dumps(line) + "\n" for line in (
            {"ledger": "cos-x", "seq": n, "cause": "slow-board"},
            {"ledger": "cos-x", "seq": flagged, "cause": "slow-board"},
            {"ledger": "cos-x", "seq": n, "cause": None})))
        self.distill()
        rows = [json.loads(line) for line in (self.state / "distill/outcomes.jsonl").read_text().splitlines()]
        self.assertEqual([{k: r[k] for k in ("v", "kind", "ledger", "seq", "cause")} for r in rows],
                         [{"v": 1, "kind": "idea", "ledger": "cos-x", "seq": n, "cause": "slow-board"}])
        self.assertIn("- cause lines refused: 2", self.report("md").splitlines())

    def test_at_most_three_asks_a_run_the_highest_ranked_first(self):
        old = self.idea("cos-a/lead-1", "idea zz", "--problem", "p")
        b1 = self.idea("cos-a/lead-1", "idea bb", "--problem", "p")
        b2 = self.idea("cos-b/lead-2", "idea bb too", "--problem", "p")
        new = self.idea("cos-a/lead-1", "idea cc", "--problem", "p")
        lessons = self.idea("cos-b/lead-2", "idea dd", "--problem", "p")
        for seq, cause in ((old, "zz"), (b1, "bb"), (b2, "bb"), (new, "cc"), (lessons, "dd")):
            self.cause(seq, cause)
        # All filed in one second: the order they were filed in still ranks zz before cc.
        self.filed_at("2026-12-01T00:00:00Z")
        self.outcomes(*({"kind": "lesson", "ledger": "cos-a", "seq": s, "task": t, "cause": "dd"}
                        for s, t in ((1, "t1"), (2, "t2"), (3, "t2"))))
        self.distill()
        # dd: 1 source and 2 tasks with lessons; bb: 2 sources; zz and cc: 1 source each, zz filed first.
        self.assertEqual(sorted(self.asks()), ["idea-ask:cos-x:bb", "idea-ask:cos-x:dd", "idea-ask:cos-x:zz"])
        self.assertIn("1. cos-x dd: asked", self.report())
        self.distill()
        self.assertEqual(len(self.asks()), 4)

    def test_no_asks_while_cos_queue_is_at_its_cap_or_unread(self):
        self.cause(self.idea("cos-a/lead-1", "idea aa", "--problem", "p"), "aa")
        for items, code, env, why in ((5, 0, {}, "0 asks of at most 3: cos queue holds 5 items of COS_QUEUE_MAX 5"),
                                      ("Traceback", 1, {}, "cos queue could not be read: Traceback"),
                                      (2, 0, {"COS_QUEUE_MAX": "x"}, "COS_QUEUE_MAX must be a whole number from 1")):
            with self.subTest(items=items, code=code, env=env):
                self.queue(items, code)
                self.distill(env=env)
                self.assertEqual(self.asks(), {})
                self.assertIn(why, self.report())
        # Its list counts whatever its exit code, as cos start reads it.
        self.queue(5, 1)
        self.distill(env={"COS_QUEUE_MAX": "6"})
        self.assertEqual(sorted(self.asks()), ["idea-ask:cos-x:aa"])
        self.assertIn("1 ask of at most 3: cos queue holds 5 items of COS_QUEUE_MAX 6", self.report())
        self.assertEqual((self.tmp / "queue.log").read_text().splitlines()[-1], "queue --json")

    def test_a_dropped_idea_filed_again_folds_into_its_row_and_new_evidence_asks_again(self):
        first = self.idea("cos-a/lead-1", "cache the board", "--evidence", "one.log")
        self.cause(first, "slow-board")
        self.distill()
        [ask] = self.asks().values()
        self.decide(ask["n"], "approve: drop: not worth a lead")
        self.distill()
        said = f"dropped by the human: not worth a lead (ask #{ask['n']})"
        self.assertEqual(self.item(first), ("answered", said))
        [told] = self.items("cos-a")
        self.assertEqual((told["to"], told["from"], told["key"]),
                         ("driver", "ideas", f"idea-outcome:cos-x:{ask['n']}:{first}"))
        self.assertIn(f"your idea #{first} in cos-x (slow-board) was {said}", told["text"])
        # Filed again with nothing new: it folds into the dropped row, which asks no one and answers it.
        again = self.idea("cos-a/lead-1", "cache the board", "--evidence", "one.log")
        self.cause(again, "slow-board")
        self.distill()
        self.assertEqual((self.asks(), self.item(ask["n"])[0]), ({}, "answered"))
        self.assertEqual(self.item(again), ("answered", said))
        self.assertIn(f"- cos-x slow-board: dropped (ask #{ask['n']}): not worth a lead", self.report())
        # With an evidence path not seen before, the row is asked again.
        fresh = self.idea("cos-a/lead-1", "cache the board, really", "--evidence", "two.log")
        self.cause(fresh, "slow-board")
        self.distill()
        [now] = [i for i in self.items("cos-x") if i["to"] == "human" and i["status"] == "open"]
        self.assertEqual(now["key"], "idea-ask:cos-x:slow-board")
        self.assertIn(f"Asked again: dropped (ask #{ask['n']}): not worth a lead, then new evidence in #{fresh}.",
                      now["text"])
        self.assertEqual(self.item(fresh), ("open", None))

    def test_a_rows_ask_holds_through_a_change_of_its_ideas_cause(self):
        n = self.idea("cos-a/lead-1", "cache the board", "--problem", "board took 9s")
        # The session names no cause: the idea is asked about as a row of its own.
        self.distill()
        [ask] = self.asks().values()
        self.assertEqual(ask["key"], f"idea-ask:cos-x:idea-{n}")
        # Given a cause, the row keeps that open ask: no second one.
        self.cause(n, "slow-board")
        self.distill()
        self.assertEqual(list(self.asks()), [f"idea-ask:cos-x:idea-{n}"])
        self.assertIn(f"1. cos-x slow-board: asked (ask #{ask['n']})", self.report())
        # Dropped, it stays dropped through another change of cause.
        self.decide(ask["n"], "approve: drop: not worth a lead")
        self.cause(n, "board-cache")
        self.distill()
        said = f"dropped by the human: not worth a lead (ask #{ask['n']})"
        self.assertEqual((self.asks(), self.item(n)), ({}, ("answered", said)))
        self.assertIn(f"- cos-x board-cache: dropped (ask #{ask['n']}): not worth a lead", self.report())

    def test_a_row_approved_to_build_is_settled_and_never_asked_again(self):
        first = self.idea("cos-a/lead-1", "cache the board", "--problem", "board took 9s")
        self.cause(first, "slow-board")
        self.distill()
        [ask] = self.asks().values()
        self.decide(ask["n"], "approve: build")
        more = self.idea("cos-b/lead-2", "cache the board reads", "--evidence", "two.log")
        self.cause(more, "slow-board")
        self.distill()
        said = f"approved to build by the human (ask #{ask['n']})"
        self.assertEqual((self.item(first), self.item(more)), (("answered", said), ("answered", said)))
        self.assertEqual((self.asks(), self.item(ask["n"])[0]), ({}, "answered"))
        self.assertEqual([i["key"] for i in self.items("cos-a") + self.items("cos-b")],
                         [f"idea-outcome:cos-x:{ask['n']}:{first}", f"idea-outcome:cos-x:{ask['n']}:{more}"])
        # A later idea of a told source, settled on the same ask, is told too.
        last = self.idea("cos-a/lead-1", "cache the board in memory", "--problem", "still 9s")
        self.cause(last, "slow-board")
        self.distill()
        told = self.items("cos-a")
        self.assertEqual([i["key"] for i in told],
                         [f"idea-outcome:cos-x:{ask['n']}:{first}", f"idea-outcome:cos-x:{ask['n']}:{last}"])
        self.assertIn(f"your idea #{last} in cos-x (slow-board) was {said}", told[-1]["text"])
        self.assertEqual(self.item(last), ("answered", said))

    def test_a_run_that_fails_once_its_session_would_start_still_triages(self):
        n = self.idea("cos-a/lead-1", "cache the board", "--problem", "board took 9s")
        # The session fails: the run fails with its error, and asks about the box all the same.
        (self.tmp / "claude-exit").write_text("1")
        self.distill(code=1)
        self.assertEqual(list(self.asks()), [f"idea-ask:cos-x:idea-{n}"])
        self.assertEqual(self.report("log").splitlines()[-1], "distill: RuntimeError: the session exited 1")
        # So does a run that returns early: no cos source repo to run the session in.
        m = self.idea("cos-b/lead-2", "split the queue page", "--problem", "slow")
        self.assertIn("distill: no cos source repo at ", self.distill(env={"COS_SRC": str(self.tmp / "gone")}, code=1))
        self.assertEqual(sorted(self.asks()), [f"idea-ask:cos-x:idea-{n}", f"idea-ask:cos-x:idea-{m}"])
        # A triage that fails too leaves the run's own error standing, its own in the log before it.
        [suggestions] = (self.state / "distill").glob("????-??-??.suggestions.md")
        suggestions.unlink()
        suggestions.mkdir()
        self.distill(code=1)
        log = self.report("log").splitlines()
        self.assertEqual(log[-1], "distill: RuntimeError: the session exited 1")
        self.assertTrue(log[-2].startswith("distill: suggestion box: IsADirectoryError: "), log)

    def test_an_answer_that_is_no_choice_of_the_human_reads_as_later(self):
        first = self.idea("cos-a/lead-1", "cache the board", "--problem", "board took 9s")
        self.cause(first, "slow-board")
        self.distill()
        [ask] = self.asks().values()
        self.ledger("cos-x", "answer", str(ask["n"]), "approve: drop", "--as", "driver")
        self.distill()
        self.assertIn(f"- cos-x slow-board: later (ask #{ask['n']})", self.report())
        self.assertIn("by driver, not build, later or drop by the human: read as later", self.report())
        self.assertEqual(self.item(first), ("open", None))

    def test_a_dry_run_shows_the_triage_and_writes_nothing(self):
        dropped = self.idea("cos-a/lead-1", "cache the board", "--problem", "board took 9s")
        self.cause(dropped, "slow-board")
        self.distill()
        [ask] = self.asks().values()
        self.decide(ask["n"], "reject: we have a cache")
        self.cause(self.idea("cos-b/lead-2", "split the queue page", "--problem", "slow"), "queue-page")
        for p in (self.state / "distill").glob("????-??-??.*"):
            p.unlink()
        filed = [*self.state.glob("*/events.jsonl"), self.state / "distill/outcomes.jsonl"]
        before = [p.read_bytes() for p in filed]
        out = self.distill("--dry-run")
        self.assertIn("# Suggestion box (dry run: nothing filed or written)", out)
        self.assertIn("- would ask: cos-x queue-page", out)
        self.assertIn(f"- would settle cos-x slow-board: answer #{dropped}", out)
        self.assertIn(f"- cos-x slow-board: dropped (ask #{ask['n']}): we have a cache", out)
        self.assertIn("distill: no closed tasks since ", out)
        self.assertEqual([p.read_bytes() for p in filed], before)
        self.assertEqual([p.name for p in (self.state / "distill").glob("????-??-??.*")
                          if p.name.endswith((".md", ".ideas.jsonl"))], [])


if __name__ == "__main__":
    unittest.main()
