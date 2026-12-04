"""The suggestion box: ideas filed with `cos flag --idea`, triaged by `cos distill` (cos/bin/ideas.py). Each test runs a
copy of the package whose review_queue.py is a stub (the queue read), over temp ledgers written by the real ledger, with
the distill session, teammates, notices and GitHub stubbed, and the human's decisions recorded by the real ledger decide
from a fake human terminal (tests/fixtures/bin/ps)."""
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
import claim
if __name__ == "__main__":
    stub = os.environ["STUB"]
    with open(f"{stub}/queue.log", "a") as log:
        log.write(json.dumps([sys.argv[1:], claim.state_root()]) + "\\n")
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
        # The real ledger, but an answer to item N fails while $STUB/fail-answer-N exists, and an ask in ledger L while
        # $STUB/fail-ask-L does.
        stub(bin_, "ledger", f'#!/bin/sh\n[ "$1" = answer ] && [ -e "$STUB/fail-answer-$2" ] && '
                             f'{{ echo "ledger: refused for the test" >&2; exit 1; }}\n'
                             f'[ "$1" = ask ] && [ -e "$STUB/fail-ask-${{LEDGER_DIR##*/}}" ] && '
                             f'{{ echo "ledger: refused for the test" >&2; exit 1; }}\n'
                             f"PYTHONPATH={shlex.quote(str(self.pkg))} exec {shlex.quote(sys.executable)} -c "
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

    def idea(self, source, text, *args, to="cos-x"):
        """Files an idea for ledger to from source, <ledger>/<task>: its seq."""
        ledger, task = source.split("/")
        code = (f"import sys; sys.path.insert(0, {str(self.pkg)!r}); from cos import cli; "
                f"sys.exit(cli.main({['flag', to, text, '--idea', *args]!r}))")
        got = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=self.tmp,
                             env=dict(self.env, LEDGER_DIR=str(self.state / ledger), LEDGER_AS=task))
        self.assertEqual((got.returncode, got.stderr), (0, ""))
        return int(re.match(rf"filed idea #(\d+) in {to};", got.stdout)[1])

    def ledger(self, ledger, *args, env=None, code=0):
        got = subprocess.run(["ledger", *args], capture_output=True, text=True,
                             env=dict(env or self.env, LEDGER_DIR=str(self.state / ledger)))
        self.assertEqual(got.returncode, code, got.stderr)
        return got.stdout

    def items(self, ledger):
        """ledger's open items."""
        return json.loads(self.ledger(ledger, "inbox", "--all", "--json"))

    def item(self, n, ledger="cos-x"):
        """(item #n's status, its answer)."""
        got = json.loads(self.ledger(ledger, "show", f"#{n}", "--json"))
        return got["status"], got["answer"]

    def asks(self, ledger="cos-x"):
        """ledger's open asks to the human."""
        return [i for i in self.items(ledger) if i["to"] == "human"]

    def asked(self, ledger="cos-x"):
        """ledger's open asks to the human, by the idea seqs that each one's key, idea-ask:<ledger>:<seqs>, names."""
        got = {}
        for i in self.asks(ledger):
            m = re.fullmatch(r"idea-ask:[^:]+:([0-9]+(?:\+[0-9]+)*)", i["key"] or "")
            if m:
                got[tuple(map(int, m[1].split("+")))] = i
        return got

    def decide(self, n, verdict, reason=None, crash=False, ledger="cos-x", code=0):
        """The human's decision on ask #n in ledger, as cos decide records it (ledger decide --answer), from a human's
        terminal; crash, the ledger stopped between the decision and the answer it writes after it."""
        env = dict(self.env, PATH=f"{ROOT / 'tests/fixtures/bin'}:{self.env['PATH']}")
        self.ledger(ledger, "decide", "-", verdict, "--id", f"{ledger}:ask:#{n}", "--kind", "ask", "--answer", str(n),
                    "--as", "human", *([f"--reason={reason}"] if reason else []), env=env, code=code)
        if crash:
            events = self.state / ledger / "events.jsonl"
            lines = events.read_text().splitlines(keepends=True)
            self.assertEqual((json.loads(lines[-1])["kind"], json.loads(lines[-2])["kind"]), ("answer", "decision"))
            events.write_text("".join(lines[:-1]))

    def rows(self, kind):
        """outcomes.jsonl's rows of kind."""
        path = self.state / "distill/outcomes.jsonl"
        rows = [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []
        return [r for r in rows if r["kind"] == kind]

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

    def week_on(self):
        """Every ask of the box's so far, in every ledger, filed over a week ago, so it no longer counts against the
        week's 3."""
        for events in self.state.glob("*/events.jsonl"):
            lines = [json.loads(line) for line in events.read_text().splitlines()]
            events.write_text("".join(json.dumps(dict(e, at="2026-11-01T00:00:00Z") if e.get("kind") == "ask"
                                                 and str(e.get("key") or "").startswith("idea-ask:") else e) + "\n"
                                      for e in lines))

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

    def summary(self):
        """The main report's line on the suggestion box, the last run's."""
        return self.report("md").split("## Suggestion box\n\n")[-1].splitlines()[0]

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
        # Each ask's key names the ideas it covers.
        asked = self.asked()
        self.assertEqual(sorted(asked), [(a, b), (c,)])
        board = asked[a, b]
        self.assertEqual((board["key"], asked[c, ]["key"]), (f"idea-ask:cos-x:{a}+{b}", f"idea-ask:cos-x:{c}"))
        self.assertEqual(board["text"].splitlines()[0], "Suggestion box, cos-x (slow-board): build it? 2 sources, "
                                                         "0 tasks with lessons on its cause.")
        self.assertIn(f"#{a} ", board["text"])
        self.assertIn(f"#{b} ", board["text"])
        self.assertEqual([o.split(":")[0] for o in board["options"]], ["build", "later", "drop"])
        self.assertEqual((board["from"], board["task"]), ("driver", None))
        open_rows = self.report().split("## Open, ranked")[1].split("## Decided")[0]
        self.assertRegex(open_rows, rf"^\s*1\. cos-x slow-board: asked \(ask #{board['n']}\); 2 sources")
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
        self.assertEqual(list(self.asked()), [(n,)])
        self.assertIn(f"1. cos-x #{n}: asked", self.report())

    def test_distill_records_an_ideas_cause_and_refuses_a_line_naming_no_idea(self):
        n = self.idea("cos-a/lead-1", "cache the board", "--problem", "board took 9s")
        flagged = json.loads(self.ledger("cos-x", "ask", "-", "FLAG from cos-a/lead-1 (-) in /r @ - -: it breaks",
                                         "--as", "flag", "--json"))["seq"]
        (self.tmp / "causes").write_text("".join(json.dumps(line) + "\n" for line in (
            {"ledger": "cos-x", "seq": n, "cause": "slow-board"},
            {"ledger": "cos-x", "seq": flagged, "cause": "slow-board"},
            {"ledger": "cos-x", "seq": n, "cause": None})))
        self.distill()
        self.assertEqual([{k: r[k] for k in ("v", "kind", "ledger", "seq", "cause")} for r in self.rows("idea")],
                         [{"v": 1, "kind": "idea", "ledger": "cos-x", "seq": n, "cause": "slow-board"}])
        self.assertIn("- cause lines refused: 2", self.report("md").splitlines())

    def test_at_most_three_asks_a_week_the_highest_ranked_first(self):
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
        self.assertEqual(sorted(self.asked()), [(old,), (b1, b2), (lessons,)])
        self.assertIn("1. cos-x dd: asked", self.report())
        # The next day's run, with room in cos queue, asks nothing: the week's 3 are filed.
        self.distill()
        self.assertEqual(sorted(self.asked()), [(old,), (b1, b2), (lessons,)])
        self.assertIn("0 asks of at most 3: 3 asks of the box's filed in the last 7 days", self.report())
        # A week on, it asks the next.
        self.filed_at("2026-11-01T00:00:00Z")
        self.distill()
        self.assertEqual(sorted(self.asked()), [(old,), (b1, b2), (new,), (lessons,)])

    def test_no_asks_while_cos_queue_is_at_its_cap_or_unread(self):
        n = self.idea("cos-a/lead-1", "idea aa", "--problem", "p")
        self.cause(n, "aa")
        for items, code, env, why in ((5, 0, {}, "0 asks of at most 3: cos queue holds 5 items of COS_QUEUE_MAX 5"),
                                      ("Traceback", 1, {}, "cos queue could not be read: Traceback"),
                                      (2, 0, {"COS_QUEUE_MAX": "x"}, "COS_QUEUE_MAX must be a whole number from 1")):
            with self.subTest(items=items, code=code, env=env):
                self.queue(items, code)
                self.distill(env=env)
                self.assertEqual(self.asks(), [])
                self.assertIn(why, self.report())
        # An item whose id is no string still counts.
        self.queue(json.dumps([{"id": []}, {"id": {}}, {"id": 1}, {}, "q"]))
        self.distill()
        self.assertEqual(self.asks(), [])
        self.assertIn("0 asks of at most 3: cos queue holds 5 items of COS_QUEUE_MAX 5", self.report())
        # Its list counts whatever its exit code, as cos start reads it.
        self.queue(5, 1)
        self.distill(env={"COS_QUEUE_MAX": "6"})
        self.assertEqual(list(self.asked()), [(n,)])
        self.assertIn("1 ask of at most 3: cos queue holds 5 items of COS_QUEUE_MAX 6", self.report())

    def test_cos_queue_is_counted_under_the_triage_state_root(self):
        self.cause(self.idea("cos-a/lead-1", "idea aa", "--problem", "p"), "aa")
        # A LEDGER_DIR elsewhere, which would point cos queue at that ledger's state root.
        elsewhere = self.tmp / "elsewhere/cos-y"
        elsewhere.mkdir(parents=True)
        (elsewhere / "events.jsonl").write_text("")
        self.distill(env={"LEDGER_DIR": str(elsewhere)})
        [read] = [json.loads(line) for line in (self.tmp / "queue.log").read_text().splitlines()]
        self.assertEqual(read, [["queue", "--json"], str(self.state)])

    def test_a_dropped_idea_filed_again_folds_into_its_row_and_new_evidence_asks_again(self):
        first = self.idea("cos-a/lead-1", "cache the board", "--evidence", "one.log")
        self.cause(first, "slow-board")
        self.distill()
        [ask] = self.asks()
        self.decide(ask["n"], "approve", "drop: not worth a lead")
        self.distill()
        said = f"dropped by the human: not worth a lead (ask #{ask['n']})"
        self.assertEqual(self.item(first), ("answered", said))
        [told] = self.items("cos-a")
        self.assertEqual((told["to"], told["from"], told["key"]),
                         ("driver", "ideas", f"idea-outcome:cos-x:{first}:{ask['n']}"))
        self.assertIn(f"your idea #{first} in cos-x (slow-board) was {said}", told["text"])
        # Filed again with nothing new: it folds into the dropped row, which asks no one and answers it.
        again = self.idea("cos-a/lead-1", "cache the board", "--evidence", "one.log")
        self.cause(again, "slow-board")
        self.distill()
        self.assertEqual((self.asks(), self.item(ask["n"])[0]), ([], "answered"))
        self.assertEqual(self.item(again), ("answered", said))
        self.assertIn(f"- cos-x slow-board: dropped (ask #{ask['n']}): not worth a lead", self.report())
        # The same idea with an evidence path not seen before is new, and the row is asked again.
        fresh = self.idea("cos-a/lead-1", "cache the board", "--evidence", "two.log")
        self.cause(fresh, "slow-board")
        self.distill()
        [now] = self.asks()
        self.assertEqual(list(self.asked()), [(first, again, fresh)])
        self.assertIn(f"Asked again: dropped (ask #{ask['n']}): not worth a lead, then new evidence in #{fresh}.",
                      now["text"])
        self.assertEqual(self.item(fresh), ("open", None))

    def test_an_idea_filed_again_with_no_cause_joins_its_dropped_row(self):
        first = self.idea("cos-a/lead-1", "cache the board", "--evidence", "one.log")
        self.cause(first, "slow-board")
        self.distill()
        [ask] = self.asks()
        self.decide(ask["n"], "approve", "drop: not worth a lead")
        self.distill()
        # The same idea, sender and evidence again, which the session gives no cause: its key finds the dropped row.
        again = self.idea("cos-a/lead-1", "cache the board", "--evidence", "one.log")
        self.distill()
        said = f"dropped by the human: not worth a lead (ask #{ask['n']})"
        self.assertEqual((self.asks(), self.item(again)), ([], ("answered", said)))
        self.assertIn(f"- cos-x slow-board: dropped (ask #{ask['n']}): not worth a lead", self.report())

    def test_an_idea_filed_while_its_row_waited_is_new_evidence_after_a_drop(self):
        first = self.idea("cos-a/lead-1", "cache the board", "--evidence", "one.log")
        self.cause(first, "slow-board")
        self.distill()
        [ask] = self.asks()
        # From another source while the ask waits: the row's open ask files no other.
        late = self.idea("cos-b/lead-2", "cache the board reads", "--problem", "9s here too")
        self.cause(late, "slow-board")
        self.distill()
        self.assertEqual(self.asks(), [ask])
        # The drop covered only the idea it asked about: the late one is asked about, and nothing is settled.
        self.decide(ask["n"], "approve", "drop: not worth a lead")
        self.distill()
        [now] = self.asks()
        self.assertEqual(list(self.asked()), [(first, late)])
        self.assertIn(f"then new evidence in #{late}.", now["text"])
        self.assertEqual((self.item(first), self.item(late)), (("open", None), ("open", None)))

    def test_a_rows_ask_holds_through_a_change_of_its_ideas_cause(self):
        n = self.idea("cos-a/lead-1", "cache the board", "--problem", "board took 9s")
        # The session names no cause: the idea is asked about as a row of its own.
        self.distill()
        [ask] = self.asks()
        self.assertEqual(list(self.asked()), [(n,)])
        self.assertIn(f"1. cos-x #{n}: asked (ask #{ask['n']})", self.report())
        # Given a cause, the row keeps that open ask: no second one.
        self.cause(n, "slow-board")
        self.distill()
        self.assertEqual(self.asks(), [ask])
        self.assertIn(f"1. cos-x slow-board: asked (ask #{ask['n']})", self.report())
        # Dropped, it stays dropped through another change of cause.
        self.decide(ask["n"], "approve", "drop: not worth a lead")
        self.cause(n, "board-cache")
        self.distill()
        said = f"dropped by the human: not worth a lead (ask #{ask['n']})"
        self.assertEqual((self.asks(), self.item(n)), ([], ("answered", said)))
        self.assertIn(f"- cos-x board-cache: dropped (ask #{ask['n']}): not worth a lead", self.report())

    def test_an_idea_moved_between_causes_keeps_its_own_decision(self):
        moved = self.idea("cos-a/lead-1", "cache the board", "--problem", "board took 9s")
        self.cause(moved, "alpha")
        self.cause(moved, "beta")
        self.distill()
        [beta] = self.asks()
        self.decide(beta["n"], "approve", "later")
        other = self.idea("cos-b/lead-2", "split the queue page", "--problem", "slow")
        self.cause(other, "alpha")
        self.distill()
        [alpha] = [a for a in self.asks() if a["n"] != beta["n"]]
        # A drop on alpha's ask, which never covered the idea that left alpha, leaves that idea later.
        self.decide(alpha["n"], "approve", "drop: not worth a lead")
        self.distill()
        self.assertEqual(self.item(moved), ("open", None))
        self.assertEqual(self.item(other)[0], "answered")
        self.assertIn(f"- cos-x beta: later (ask #{beta['n']})", self.report())
        self.assertIn(f"- cos-x alpha: dropped (ask #{alpha['n']}): not worth a lead", self.report())

    def test_asks_on_two_rows_that_merge_both_wait_and_the_latest_decision_holds(self):
        a = self.idea("cos-a/lead-1", "cache the board", "--problem", "board took 9s")
        b = self.idea("cos-b/lead-2", "memoize board reads", "--problem", "9s here too")
        # No causes yet: two rows, an ask each.
        self.distill()
        first, second = self.asks()
        # One cause for both: one row, both its asks shown, and no third.
        self.cause(a, "slow-board")
        self.cause(b, "slow-board")
        self.distill()
        self.assertEqual(self.asks(), [first, second])
        self.assertIn(f"1. cos-x slow-board: asked (ask #{first['n']}, #{second['n']})", self.report())
        # Built on one ask, the row still waits on the other: no idea is answered.
        self.decide(first["n"], "approve", "build")
        self.distill()
        self.assertEqual((self.item(a), self.item(b)), (("open", None), ("open", None)))
        self.assertIn(f"1. cos-x slow-board: asked (ask #{second['n']})", self.report())
        # The later decision is the row's.
        self.decide(second["n"], "approve", "drop: one cache is enough")
        self.distill()
        said = f"dropped by the human: one cache is enough (ask #{second['n']})"
        self.assertEqual((self.item(a), self.item(b)), (("answered", said), ("answered", said)))

    def test_a_ledger_a_symlink_also_names_is_asked_about_once(self):
        (self.state / "twin").symlink_to(self.state / "cos-x")
        n = self.idea("cos-a/lead-1", "cache the board", "--problem", "board took 9s")
        self.cause(n, "slow-board")
        self.distill()
        self.assertEqual([a["key"] for a in self.asks()], [f"idea-ask:cos-x:{n}"])
        self.assertNotIn("twin", self.report())

    def test_a_ledger_renamed_with_its_old_name_left_as_a_symlink_keeps_its_decisions(self):
        n = self.idea("cos-a/lead-1", "cache the board", "--problem", "board took 9s")
        self.cause(n, "slow-board")
        self.distill()
        [ask] = self.asks()
        self.decide(ask["n"], "approve", "later")
        (self.state / "cos-x").rename(self.state / "cache")
        (self.state / "cos-x").symlink_to(self.state / "cache")
        self.distill()
        self.assertEqual(self.asks("cache"), [])

    def test_a_ledger_whose_only_name_is_a_symlink_is_still_read(self):
        n = self.idea("cos-a/lead-1", "cache the board", "--problem", "board took 9s")
        self.cause(n, "slow-board")
        self.distill()
        [ask] = self.asks()
        self.decide(ask["n"], "approve", "drop")
        (self.state / "cos-x").rename(self.tmp / "moved")
        (self.state / "cos-x").symlink_to(self.tmp / "moved")
        self.distill()
        self.assertEqual(self.item(n), ("answered", f"dropped by the human (ask #{ask['n']})"))
        self.assertEqual(self.asks(), [])

    def test_an_idea_filed_from_an_alias_of_its_ledger_tells_that_ledger(self):
        (self.state / "twin").symlink_to(self.state / "cos-a")
        n = self.idea("twin/lead-1", "cache the board", "--problem", "board took 9s")
        self.cause(n, "slow-board")
        self.distill()
        [ask] = self.asks()
        self.decide(ask["n"], "approve", "build")
        self.distill()
        self.assertEqual([i["key"] for i in self.items("cos-a")], [f"idea-outcome:cos-x:{n}:{ask['n']}"])

    def test_one_task_filing_through_an_alias_of_its_ledger_is_one_source(self):
        (self.state / "twin").symlink_to(self.state / "cos-a")
        self.idea("cos-a/lead-1", "cache the board", "--problem", "board took 9s")
        self.idea("twin/lead-1", "cache the board", "--problem", "board took 9s")
        self.distill()
        self.assertEqual(len(self.asks()), 1)

    def test_a_renamed_ledger_keeps_its_causes_and_tells_no_one_twice(self):
        first = self.idea("cos-a/lead-1", "cache the board", "--problem", "board took 9s")
        self.cause(first, "slow-board")
        self.distill()
        [ask] = self.asks()
        self.decide(ask["n"], "approve", "build")
        (self.tmp / f"fail-answer-{first}").touch()  # told, but the idea stays open
        self.distill()
        told = self.items("cos-a")
        self.assertEqual(len(told), 1)
        (self.tmp / f"fail-answer-{first}").unlink()
        more = self.idea("cos-b/lead-2", "cache the board reads", "--evidence", "two.log")
        self.cause(more, "slow-board")
        (self.state / "cos-x").rename(self.state / "cache")
        (self.state / "cos-x").symlink_to(self.state / "cache")
        self.distill()
        said = f"approved to build by the human (ask #{ask['n']})"
        self.assertEqual((self.item(first, "cache"), self.item(more, "cache")), (("answered", said), ("answered", said)))
        self.assertEqual(self.items("cos-a"), told)

    def test_rows_never_share_an_ask_whatever_their_names(self):
        (self.state / "cos y").mkdir()
        (self.state / "cos y/events.jsonl").write_text("")
        long = "a" * 125
        one = self.idea("cos-a/lead-1", "idea one", "--problem", "p")
        two = self.idea("cos-a/lead-1", "idea two", "--problem", "p")
        bare = self.idea("cos-a/lead-1", "idea three", "--problem", "p")
        named = self.idea("cos-b/lead-2", "idea four", "--problem", "p")
        spaced = self.idea("cos-a/lead-1", "idea five", "--problem", "p", to="cos y")
        # Two causes past the key's 128 characters that share a prefix, and a cause spelled like an uncaused idea's.
        self.cause(one, f"{long}-one")
        self.cause(two, f"{long}-two")
        self.cause(named, f"idea-{bare}")
        self.distill()
        self.week_on()
        self.distill()
        self.assertEqual((len(self.asks()), len(self.asks("cos y"))), (4, 1))
        self.assertEqual(sorted(self.asked()), [(one,), (two,), (bare,), (named,)])
        self.assertEqual(list(self.asked("cos y")), [(spaced,)])
        self.assertNotIn("the ask failed", self.report())

    def test_a_decision_recorded_before_its_answer_decides_the_ask_and_answers_it(self):
        n = self.idea("cos-a/lead-1", "cache the board", "--problem", "board took 9s")
        self.cause(n, "slow-board")
        self.distill()
        [ask] = self.asks()
        self.decide(ask["n"], "approve", "drop: not worth a lead", crash=True)
        self.assertEqual(self.item(ask["n"]), ("open", None))
        self.distill()
        said = f"dropped by the human: not worth a lead (ask #{ask['n']})"
        # The ask is answered from its decision, so cos queue lists it no more and it takes no second decision.
        self.assertEqual((self.item(n), self.item(ask["n"]), self.asks()),
                         (("answered", said), ("answered", "approve: drop: not worth a lead"), []))
        self.decide(ask["n"], "approve", "build", code=1)
        self.assertIn(f"- cos-x slow-board: dropped (ask #{ask['n']}): not worth a lead", self.report())

    def test_an_ask_decided_but_still_open_takes_no_second_decision(self):
        n = self.idea("cos-a/lead-1", "cache the board", "--problem", "board took 9s")
        self.cause(n, "slow-board")
        self.distill()
        [ask] = self.asks()
        self.decide(ask["n"], "approve", "drop: not worth a lead", crash=True)
        # cos queue still lists the ask, open, but the ledger takes no other decision on it, before a run answers it
        # or after a run fails to.
        self.decide(ask["n"], "approve", "build", code=1)
        (self.tmp / f"fail-answer-{ask['n']}").touch()
        self.distill()
        self.assertEqual(self.item(ask["n"]), ("open", None))
        self.decide(ask["n"], "approve", "build", code=1)
        self.assertIn(f"- cos-x slow-board: dropped (ask #{ask['n']}): not worth a lead", self.report())

    def test_a_decision_recorded_before_its_answer_leaves_the_driver_its_copy_once(self):
        n = self.idea("cos-a/lead-1", "cache the board", "--problem", "board took 9s")
        self.cause(n, "slow-board")
        self.distill()
        [ask] = self.asks()
        self.decide(ask["n"], "approve", "build", crash=True)
        # cos decide's copy for the driver, written after the answer, was lost with it: the run leaves one in its
        # place, though the ask's answer fails.
        (self.tmp / f"fail-answer-{ask['n']}").touch()
        self.distill()
        [told] = [i for i in self.items("cos-x") if i["to"] == "driver"]
        self.assertEqual((told["from"], told["task"], told["key"]), ("ideas", None, f"idea-decided:{ask['n']}"))
        self.assertIn(f"the human decided approve: build on ask #{ask['n']} in cos-x", told["text"])
        self.assertIn("Suggestion box, cos-x (slow-board): build it?", told["text"])
        # The driver reads it before a run answers the ask: it is left once.
        self.ledger("cos-x", "answer", str(told["n"]), "seen", "--as", "driver")
        (self.tmp / f"fail-answer-{ask['n']}").unlink()
        self.distill()
        self.assertEqual(self.item(ask["n"]), ("answered", "approve: build"))
        self.assertEqual([i for i in self.items("cos-x") if i["to"] == "driver"], [])

    def test_a_decision_whose_copy_reached_the_ledger_leaves_no_other(self):
        n = self.idea("cos-a/lead-1", "cache the board", "--problem", "board took 9s")
        self.cause(n, "slow-board")
        self.distill()
        [ask] = self.asks()
        env = dict(self.env, PATH=f"{ROOT / 'tests/fixtures/bin'}:{self.env['PATH']}")
        decided = json.loads(self.ledger("cos-x", "decide", "-", "approve", "--id", f"cos-x:ask:#{ask['n']}", "--kind",
                                         "ask", "--answer", str(ask["n"]), "--reason=build", "--tell", "driver",
                                         "--text=cos decide: build", "--as", "human", "--json", env=env))
        # A log holding the decision and the driver's copy but not the answer between them, which only an edit by hand
        # leaves: ledger decide writes the answer first, and a log has no gaps.
        events = self.state / "cos-x/events.jsonl"
        lines = events.read_text().splitlines(keepends=True)
        decision, answer, copy = map(json.loads, lines[-3:])
        self.assertEqual((decision["kind"], answer["kind"], copy["kind"]), ("decision", "answer", "ask"))
        events.write_text("".join(lines[:-2]) + json.dumps(dict(copy, seq=answer["seq"]), sort_keys=True) + "\n")
        self.distill()
        self.assertEqual(self.item(ask["n"]), ("answered", "approve: build"))
        self.assertEqual([i["key"] for i in self.items("cos-x") if i["to"] == "driver"],
                         [f"decision:cos-x:ask:#{ask['n']}#{decided['seq']}"])
        self.assertEqual(decided["seq"], decision["seq"])

    def test_a_plain_answer_on_a_merged_rows_other_ask_yields_to_the_humans_decision(self):
        a = self.idea("cos-a/lead-1", "cache the board", "--problem", "board took 9s")
        b = self.idea("cos-b/lead-2", "memoize board reads", "--problem", "9s here too")
        self.distill()
        first, second = self.asks()
        self.cause(a, "slow-board")
        self.cause(b, "slow-board")
        self.decide(first["n"], "approve", "build")
        # The driver closes the other ask as a duplicate after the human decided the first.
        self.ledger("cos-x", "answer", str(second["n"]), f"duplicate of #{first['n']}", "--as", "driver")
        self.distill()
        said = f"approved to build by the human (ask #{first['n']})"
        self.assertEqual((self.item(a), self.item(b)), (("answered", said), ("answered", said)))
        self.assertIn(f"- cos-x slow-board: building (ask #{first['n']})", self.report())

    def test_a_dropped_idea_filed_again_under_a_cause_of_its_own_asks_no_one(self):
        first = self.idea("cos-a/lead-1", "cache the board", "--evidence", "one.log")
        self.distill()
        [ask] = self.asks()
        self.decide(ask["n"], "approve", "drop: not worth a lead")
        self.distill()
        # The same idea, sender and evidence, and the session gives only the refile a cause.
        again = self.idea("cos-a/lead-1", "Cache the  board", "--evidence", "one.log")
        self.cause(again, "slow-board")
        self.distill()
        said = f"dropped by the human: not worth a lead (ask #{ask['n']})"
        self.assertEqual((self.asks(), self.item(first), self.item(again)),
                         ([], ("answered", said), ("answered", said)))
        self.assertIn(f"- cos-x slow-board: dropped (ask #{ask['n']}): not worth a lead", self.report())

    def test_a_dropped_idea_filed_again_with_less_evidence_asks_no_one(self):
        first = self.idea("cos-a/lead-1", "cache the board", "--evidence", "one.log", "--evidence", "two.log")
        self.distill()
        [ask] = self.asks()
        self.decide(ask["n"], "approve", "drop: not worth a lead")
        self.distill()
        fewer = self.idea("cos-a/lead-1", "cache the board", "--evidence", "one.log")
        self.distill()
        said = f"dropped by the human: not worth a lead (ask #{ask['n']})"
        self.assertEqual((self.asks(), self.item(fewer)), ([], ("answered", said)))
        self.assertIn(f"- cos-x #{first}: dropped (ask #{ask['n']}): not worth a lead", self.report())

    def test_an_idea_split_from_its_row_and_filed_again_there_brings_nothing_new(self):
        a = self.idea("cos-a/lead-1", "cache the board", "--evidence", "one.log")
        b = self.idea("cos-b/lead-2", "memoize board reads", "--evidence", "two.log")
        self.cause(a, "slow-board")
        self.cause(b, "slow-board")
        self.distill()
        [ask] = self.asks()
        self.decide(ask["n"], "approve", "drop: not worth a lead")
        self.distill()
        # b moves to a cause of its own, then its sender files it again, with the path the ask showed, under a's.
        self.cause(b, "board-reads")
        again = self.idea("cos-b/lead-2", "memoize board reads", "--evidence", "two.log")
        self.cause(again, "slow-board")
        self.distill()
        said = f"dropped by the human: not worth a lead (ask #{ask['n']})"
        self.assertEqual((self.asks(), self.item(again)), ([], ("answered", said)))
        self.assertIn(f"- cos-x slow-board: dropped (ask #{ask['n']}): not worth a lead", self.report())

    def test_an_idea_settled_with_its_row_keeps_the_decision_through_a_change_of_cause(self):
        first = self.idea("cos-a/lead-1", "cache the board", "--evidence", "one.log")
        self.cause(first, "slow-board")
        self.distill()
        [ask] = self.asks()
        self.decide(ask["n"], "approve", "drop: not worth a lead")
        self.distill()
        # Another idea of its sender's, with the evidence the ask showed, joins the dropped row and takes its drop.
        other = self.idea("cos-a/lead-1", "memoize board reads", "--evidence", "one.log")
        self.cause(other, "slow-board")
        self.distill()
        said = f"dropped by the human: not worth a lead (ask #{ask['n']})"
        self.assertEqual(self.item(other), ("answered", said))
        # Moved to a cause of its own, then filed again as it was: the drop holds.
        self.cause(other, "board-reads")
        again = self.idea("cos-a/lead-1", "memoize board reads", "--evidence", "one.log")
        self.distill()
        self.assertEqual((self.asks(), self.item(again)), ([], ("answered", said)))
        self.assertIn(f"- cos-x board-reads: dropped (ask #{ask['n']}): not worth a lead", self.report())

    def test_only_settles_own_answer_written_after_the_decision_carries_it_to_an_idea_filed_again(self):
        board = self.idea("cos-a/lead-1", "cache the board", "--problem", "board took 9s")
        self.cause(board, "slow-board")
        self.distill()
        [ask] = self.asks()
        # Ideas on other matters, each answered from ideas naming the ask: in words of its own, in settle's words before
        # the human decided, and in settle's words for a verdict the human did not give.
        words = ("keep the audit log a year", "keep the audit log a month", "keep the audit log a week")
        own, early, wrong = [self.idea("cos-b/lead-2", w, "--problem", "p") for w in words]
        self.ledger("cos-x", "answer", str(own), f"withdrawn pending discussion (ask #{ask['n']})", "--as", "ideas")
        self.ledger("cos-x", "answer", str(early), f"approved to build by the human (ask #{ask['n']})", "--as", "ideas")
        self.decide(ask["n"], "approve", "build")
        self.ledger("cos-x", "answer", str(wrong), f"dropped by the human (ask #{ask['n']})", "--as", "ideas")
        self.distill()
        self.assertEqual(self.item(board), ("answered", f"approved to build by the human (ask #{ask['n']})"))
        # Filed again, each is asked about: the human's build on the board reaches none of them.
        again = [self.idea("cos-b/lead-2", w, "--problem", "p") for w in words]
        self.week_on()
        self.distill()
        self.assertEqual([self.item(n) for n in again], [("open", None)] * 3)
        self.assertEqual(sorted(self.asked()), [(own, again[0]), (early, again[1]), (wrong, again[2])])

    def test_a_dropped_idea_filed_again_with_evidence_an_earlier_drop_showed_asks_no_one(self):
        first = self.idea("cos-a/lead-1", "cache the board", "--evidence", "one.log")
        self.cause(first, "slow-board")
        self.distill()
        [one] = self.asks()
        self.decide(one["n"], "approve", "drop: not worth a lead")
        self.distill()
        second = self.idea("cos-a/lead-1", "cache the board", "--evidence", "two.log")
        self.cause(second, "board-cache")
        self.distill()
        [two] = self.asks()
        self.assertEqual(list(self.asked()), [(second,)])
        self.decide(two["n"], "approve", "drop: still not")
        self.distill()
        # The human dropped it seeing each path: filed again with the first, it asks no one.
        third = self.idea("cos-a/lead-1", "cache the board", "--evidence", "one.log")
        self.distill()
        said = f"dropped by the human: still not (ask #{two['n']})"
        self.assertEqual((self.asks(), self.item(third)), ([], ("answered", said)))

    def test_one_run_asks_once_about_an_idea_filed_under_two_causes(self):
        first = self.idea("cos-a/lead-1", "cache the board", "--evidence", "one.log", "--evidence", "two.log")
        second = self.idea("cos-a/lead-1", "cache the board", "--evidence", "one.log")
        self.cause(first, "slow-board")
        self.cause(second, "board-cache")
        self.distill()
        # One ask, on the first row; the other row's idea is the same idea, which waits on it.
        [ask] = self.asks()
        self.assertEqual(list(self.asked()), [(first,)])
        self.assertIn(f"cos-x board-cache: asked (ask #{ask['n']})", self.report())
        self.decide(ask["n"], "approve", "drop: not worth a lead")
        self.distill()
        said = f"dropped by the human: not worth a lead (ask #{ask['n']})"
        self.assertEqual((self.asks(), self.item(first), self.item(second)),
                         ([], ("answered", said), ("answered", said)))

    def test_a_row_waiting_on_an_ask_keeps_it_when_an_ask_filed_this_run_reaches_it_too(self):
        board = self.idea("cos-a/lead-1", "cache the board", "--problem", "board took 9s")
        self.cause(board, "slow-board")
        self.distill()
        [old] = self.asks()
        # The same idea under two causes: one joins the waiting row, the other is a row of its own, asked this run.
        page = self.idea("cos-b/lead-2", "split the queue page", "--problem", "slow")
        self.cause(page, "queue-page")
        joined = self.idea("cos-b/lead-2", "split the queue page", "--evidence", "one.log")
        self.cause(joined, "slow-board")
        self.distill()
        [new] = [a for a in self.asks() if a["n"] != old["n"]]
        self.assertEqual(sorted(self.asked()), [(board,), (page,)])
        self.assertIn(f"1. cos-x slow-board: asked (ask #{old['n']}, #{new['n']})", self.report())

    def test_a_row_an_ask_filed_this_run_reaches_is_not_settled_by_an_older_decision(self):
        first = self.idea("cos-a/lead-1", "cache the board", "--evidence", "one.log")
        self.cause(first, "slow-board")
        self.distill()
        [old] = self.asks()
        self.decide(old["n"], "approve", "drop: not worth a lead")
        self.distill()
        # The idea with a new path asks again; with the old path, under another cause, it waits on that ask.
        fresh = self.idea("cos-a/lead-1", "cache the board", "--evidence", "two.log")
        self.cause(fresh, "slow-board")
        stale = self.idea("cos-a/lead-1", "cache the board", "--evidence", "one.log")
        self.cause(stale, "board-cache")
        self.distill()
        [new] = self.asks()
        self.assertEqual(self.item(stale), ("open", None))
        self.assertIn(f"cos-x board-cache: asked (ask #{new['n']})", self.report())
        self.decide(new["n"], "approve", "build")
        self.distill()
        said = f"approved to build by the human (ask #{new['n']})"
        self.assertEqual((self.item(fresh), self.item(stale)), (("answered", said), ("answered", said)))

    def test_an_idea_answered_before_the_triage_reads_it_is_no_new_evidence(self):
        first = self.idea("cos-a/lead-1", "cache the board", "--problem", "board took 9s")
        self.cause(first, "slow-board")
        self.distill()
        [ask] = self.asks()
        self.decide(ask["n"], "approve", "drop: not worth a lead")
        self.distill()
        # Another source's idea on the cause, which its sender withdraws before a run reads it.
        other = self.idea("cos-b/lead-2", "cache the board reads", "--problem", "9s here too")
        self.cause(other, "slow-board")
        self.ledger("cos-x", "answer", str(other), "withdrawn", "--as", "flag")
        self.distill()
        self.assertEqual((self.asks(), self.item(other)), ([], ("answered", "withdrawn")))
        self.assertIn(f"- cos-x slow-board: dropped (ask #{ask['n']}): not worth a lead", self.report())

    def test_a_tell_that_fails_leaves_its_idea_open_and_the_next_run_tells_it(self):
        n = self.idea("cos-a/lead-1", "cache the board", "--problem", "board took 9s")
        self.cause(n, "slow-board")
        self.distill()
        [ask] = self.asks()
        self.decide(ask["n"], "approve", "drop: not worth a lead")
        (self.tmp / "fail-ask-cos-a").touch()
        self.distill()
        self.assertEqual((self.item(n), self.items("cos-a")), (("open", None), []))
        self.assertIn(f"telling cos-a about #{n} failed, so it stays open for the next run: ledger: refused for the "
                      "test", self.report())
        self.assertIn("0 rows settled", self.summary())
        (self.tmp / "fail-ask-cos-a").unlink()
        self.distill()
        said = f"dropped by the human: not worth a lead (ask #{ask['n']})"
        self.assertEqual(self.item(n), ("answered", said))
        self.assertEqual([i["key"] for i in self.items("cos-a")], [f"idea-outcome:cos-x:{n}:{ask['n']}"])
        self.assertIn("1 row settled", self.summary())

    def test_an_idea_from_a_ledger_not_on_this_machine_is_answered_untold(self):
        n = json.loads(self.ledger("cos-x", "ask", "-", "IDEA from cos-gone/lead-1 (-) in /r @ - -: cache the board\n"
                                   "problem: slow", "--to", "ideas", "--as", "flag", "--json"))["seq"]
        self.distill()
        [ask] = self.asks()
        self.decide(ask["n"], "approve", "drop: not worth a lead")
        self.distill()
        self.assertEqual(self.item(n), ("answered", f"dropped by the human: not worth a lead (ask #{ask['n']})"))
        self.assertIn(f"cos-gone/lead-1 is in no ledger on this machine, so no one is told about #{n}", self.report())
        self.assertIn("1 row settled", self.summary())

    def test_a_tell_its_source_closed_before_the_idea_was_answered_is_not_told_again(self):
        n = self.idea("cos-a/lead-1", "cache the board", "--problem", "board took 9s")
        self.cause(n, "slow-board")
        self.distill()
        [ask] = self.asks()
        self.decide(ask["n"], "approve", "drop: not worth a lead")
        (self.tmp / f"fail-answer-{n}").touch()
        self.distill()
        [told] = self.items("cos-a")
        # Its source reads the tell and closes it before a run answers the idea: it is told once.
        (self.tmp / f"fail-answer-{n}").unlink()
        self.ledger("cos-a", "answer", str(told["n"]), "seen", "--as", "driver")
        self.distill()
        self.assertEqual((self.item(n)[0], self.items("cos-a")), ("answered", []))

    def test_a_later_decision_on_an_idea_its_source_was_told_about_is_told_too(self):
        n = self.idea("cos-a/lead-1", "cache the board", "--evidence", "one.log")
        self.cause(n, "slow-board")
        self.distill()
        [drop] = self.asks()
        self.decide(drop["n"], "approve", "drop: not worth a lead")
        (self.tmp / f"fail-answer-{n}").touch()
        self.distill()
        # Its source is told of the drop, the idea left open; new evidence asks again, and the human builds it.
        fresh = self.idea("cos-b/lead-2", "cache the board reads", "--evidence", "two.log")
        self.cause(fresh, "slow-board")
        self.distill()
        [build] = self.asks()
        self.decide(build["n"], "approve", "build")
        (self.tmp / f"fail-answer-{n}").unlink()
        self.distill()
        said = f"approved to build by the human (ask #{build['n']})"
        self.assertEqual(self.item(n), ("answered", said))
        told = self.items("cos-a")
        self.assertEqual([i["key"] for i in told],
                         [f"idea-outcome:cos-x:{n}:{drop['n']}", f"idea-outcome:cos-x:{n}:{build['n']}"])
        self.assertIn(f"your idea #{n} in cos-x (slow-board) was {said}", told[-1]["text"])

    def test_a_settled_idea_with_no_cause_is_not_counted_open(self):
        n = self.idea("cos-a/lead-1", "cache the board", "--problem", "board took 9s")
        self.distill()
        self.assertIn("- note: 1 open idea with no cause yet", self.report())
        [ask] = self.asks()
        self.decide(ask["n"], "approve", "drop: not worth a lead")
        self.distill()
        self.assertEqual(self.item(n)[0], "answered")
        self.assertNotIn("open idea with no cause yet", self.report())

    def test_ledgers_named_alike_once_hashed_tell_one_source_twice(self):
        # A ledger whose name no key holds, and one named as that name's hash.
        for name in ("team ledger", "b8ee7636efe5d179"):
            (self.state / name).mkdir()
            (self.state / name / "events.jsonl").write_text("")
            n = self.idea("cos-a/lead-1", "cache the board", "--problem", "board took 9s", to=name)
            self.assertEqual(n, 1)
        self.distill()
        for name in ("team ledger", "b8ee7636efe5d179"):
            [ask] = self.asks(name)
            self.decide(ask["n"], "approve", "drop: not worth a lead", ledger=name)
        self.distill()
        self.assertEqual(sorted(i["key"] for i in self.items("cos-a")),
                         ["idea-outcome:=b8ee7636efe5d179:1:2", "idea-outcome:b8ee7636efe5d179:1:2"])

    def test_an_answer_that_is_no_decision_of_the_humans_reads_as_later(self):
        first = self.idea("cos-a/lead-1", "cache the board", "--problem", "board took 9s")
        self.cause(first, "slow-board")
        self.distill()
        [ask] = self.asks()
        # A plain answer names its actor, whoever writes it: only ledger decide records the human's decision.
        self.ledger("cos-x", "answer", str(ask["n"]), "approve: drop: not worth a lead", "--as", "human")
        self.distill()
        self.assertIn(f"- cos-x slow-board: later (ask #{ask['n']})", self.report())
        self.assertIn(f"ask #{ask['n']} in cos-x was answered 'approve: drop: not worth a lead' with no decision of "
                      "the human's: read as later", self.report())
        self.assertEqual(self.item(first), ("open", None))
        # So does a decision that is none of build, later or drop.
        other = self.idea("cos-b/lead-2", "split the queue page", "--problem", "slow")
        self.cause(other, "queue-page")
        self.distill()
        [ask] = self.asks()
        self.decide(ask["n"], "approve", "maybe: next month")
        self.distill()
        self.assertIn(f"- cos-x queue-page: later (ask #{ask['n']})", self.report())
        self.assertIn(f"ask #{ask['n']} in cos-x: the human decided approve 'maybe: next month', not build, later or "
                      "drop: read as later", self.report())
        self.assertEqual(self.item(other), ("open", None))

    def test_a_settle_whose_answer_fails_is_not_settled_and_tells_each_idea_once(self):
        one = self.idea("cos-a/lead-1", "cache the board", "--problem", "board took 9s")
        two = self.idea("cos-a/lead-1", "memoize board reads", "--problem", "9s")
        self.cause(one, "slow-board")
        self.cause(two, "slow-board")
        self.distill()
        [ask] = self.asks()
        self.decide(ask["n"], "approve", "drop: not worth a lead")
        (self.tmp / f"fail-answer-{two}").touch()
        self.distill()
        told = [f"idea-outcome:cos-x:{one}:{ask['n']}", f"idea-outcome:cos-x:{two}:{ask['n']}"]
        self.assertEqual((self.item(one)[0], self.item(two)[0]), ("answered", "open"))
        self.assertEqual([i["key"] for i in self.items("cos-a")], told)
        self.assertIn(f"answering #{two} failed, so it stays open for the next run: ledger: refused for the test",
                      self.report())
        self.assertIn("0 rows settled", self.summary())
        # The retry answers the other and files no second tell: its source is told once.
        (self.tmp / f"fail-answer-{two}").unlink()
        self.distill()
        self.assertEqual(self.item(two)[0], "answered")
        self.assertEqual([i["key"] for i in self.items("cos-a")], told)
        self.assertIn("1 row settled", self.summary())

    def test_a_row_approved_to_build_is_settled_and_never_asked_again(self):
        first = self.idea("cos-a/lead-1", "cache the board", "--problem", "board took 9s")
        self.cause(first, "slow-board")
        self.distill()
        [ask] = self.asks()
        self.decide(ask["n"], "approve", "build")
        more = self.idea("cos-b/lead-2", "cache the board reads", "--evidence", "two.log")
        self.cause(more, "slow-board")
        self.distill()
        said = f"approved to build by the human (ask #{ask['n']})"
        self.assertEqual((self.item(first), self.item(more)), (("answered", said), ("answered", said)))
        self.assertEqual((self.asks(), self.item(ask["n"])[0]), ([], "answered"))
        self.assertEqual([i["key"] for i in self.items("cos-a") + self.items("cos-b")],
                         [f"idea-outcome:cos-x:{first}:{ask['n']}", f"idea-outcome:cos-x:{more}:{ask['n']}"])
        # A later idea of a told source is told by an item of its own.
        last = self.idea("cos-a/lead-1", "cache the board in memory", "--problem", "still 9s")
        self.cause(last, "slow-board")
        self.distill()
        told = self.items("cos-a")
        self.assertEqual([i["key"] for i in told],
                         [f"idea-outcome:cos-x:{first}:{ask['n']}", f"idea-outcome:cos-x:{last}:{ask['n']}"])
        self.assertIn(f"your idea #{last} in cos-x (slow-board) was {said}", told[-1]["text"])
        self.assertEqual(self.item(last), ("answered", said))

    def test_only_a_flags_taskless_idea_is_in_the_box(self):
        header = "IDEA from cos-a/lead-1 (-) in /r @ - -: "
        # A question on the task of a lead named ideas, one from the driver, and one with no IDEA header.
        self.ledger("cos-x", "new", "t1", "Cache work", "--lead", "ideas")
        self.ledger("cos-x", "ask", "t1", header + "which cache?", "--to", "ideas", "--as", "flag")
        self.ledger("cos-x", "ask", "-", header + "cache it", "--to", "ideas", "--as", "driver")
        self.ledger("cos-x", "ask", "-", "cache it", "--to", "ideas", "--as", "flag")
        self.distill()
        self.assertEqual((self.asks(), len(self.items("cos-x"))), ([], 3))
        self.assertFalse((self.tmp / "claude.log").exists())
        self.assertIn("## Open, ranked\n\n- none\n", self.report())

    def test_a_torn_last_line_is_no_idea(self):
        self.idea("cos-a/lead-1", "cache the board", "--problem", "board took 9s")
        events = self.state / "cos-x/events.jsonl"
        events.write_bytes(events.read_bytes().rstrip(b"\n"))
        self.distill()
        self.assertEqual(self.asks(), [])
        self.assertFalse((self.tmp / "claude.log").exists())
        self.assertIn("## Open, ranked\n\n- none\n", self.report())

    def test_an_ask_holds_its_ideas_in_its_key_so_a_run_stopped_after_it_loses_no_decision(self):
        n = self.idea("cos-a/lead-1", "cache the board", "--problem", "board took 9s")
        self.cause(n, "slow-board")
        self.distill()
        [ask] = self.asks()
        outcomes = self.state / "distill/outcomes.jsonl"

        def stopped():
            """outcomes.jsonl as a run left it that stopped right after the ledger took the ask: the causes alone."""
            outcomes.write_text("".join(line + "\n" for line in outcomes.read_text().splitlines()
                                        if json.loads(line)["kind"] == "idea"))
        # A retry finds the open ask, with no second one.
        stopped()
        self.distill()
        self.assertEqual(self.asks(), [ask])
        # The human's drop holds, whatever outcomes.jsonl holds.
        stopped()
        self.decide(ask["n"], "approve", "drop: not worth a lead")
        self.distill()
        said = f"dropped by the human: not worth a lead (ask #{ask['n']})"
        self.assertEqual((self.asks(), self.item(n)), ([], ("answered", said)))
        self.assertEqual(ask["key"], f"idea-ask:cos-x:{n}")

    def test_a_row_of_more_ideas_than_an_asks_key_holds_is_asked_about_the_newest(self):
        name = "l" * 64  # the longest ledger name a key holds as it is
        (self.state / name).mkdir()
        (self.state / name / "events.jsonl").write_text("")
        header = "IDEA from cos-a/lead-1 (-) in /r @ - -: "
        filed = [json.loads(self.ledger(name, "ask", "-", f"{header}idea {k}\nproblem: slow", "--to", "ideas",
                                        "--as", "flag", "--json"))["seq"] for k in range(22)]
        self.outcomes(*({"kind": "idea", "ledger": name, "seq": n, "cause": "board"} for n in filed))
        self.distill()
        # All 22 seqs overflow the key's 128 characters: the ask covers the 21 newest, its key 128 long.
        [ask] = self.asks(name)
        self.assertEqual((list(self.asked(name)), len(ask["key"])), ([tuple(filed[1:])], 128))
        # The idea it left out, from a source the drop covered, with no evidence, is dropped with the rest.
        self.decide(ask["n"], "approve", "drop: not worth a lead", ledger=name)
        self.distill()
        said = f"dropped by the human: not worth a lead (ask #{ask['n']})"
        self.assertEqual((self.asks(name), self.item(filed[0], name)), ([], ("answered", said)))

    def test_an_ask_again_on_a_row_past_its_key_covers_the_new_evidence_first(self):
        name = "l" * 64
        (self.state / name).mkdir()
        (self.state / name / "events.jsonl").write_text("")
        # 22 ideas, the first from a source of its own.
        filed = [json.loads(self.ledger(name, "ask", "-", f"IDEA from {source} (-) in /r @ - -: idea {k}\nproblem: "
                                        "slow", "--to", "ideas", "--as", "flag", "--json"))["seq"]
                 for k, source in enumerate(["cos-b/lead-2"] + ["cos-a/lead-1"] * 21)]
        self.outcomes(*({"kind": "idea", "ledger": name, "seq": n, "cause": "board"} for n in filed))
        self.distill()
        [ask] = self.asks(name)
        self.assertEqual(list(self.asked(name)), [tuple(filed[1:])])
        self.decide(ask["n"], "approve", "drop: not worth a lead", ledger=name)
        self.distill()
        # The idea the drop left out comes from a source it never showed: asked about first, with the newest that fit.
        [again] = self.asks(name)
        self.assertEqual(list(self.asked(name)), [(filed[0], *filed[2:])])
        self.decide(again["n"], "approve", "drop: still not", ledger=name)
        self.distill()
        said = f"dropped by the human: still not (ask #{again['n']})"
        self.assertEqual((self.asks(name), {self.item(n, name) for n in filed}), ([], {("answered", said)}))

    def test_an_ask_covers_only_the_ideas_whose_lines_fit_cos_queues_whole_question(self):
        header = "IDEA from cos-a/lead-1 (-) in /r @ - -: "
        paths = {}
        for k in range(12):
            n = json.loads(self.ledger("cos-x", "ask", "-", f"{header}idea {k} {'x' * 180}\nproblem: {'p' * 190}\n"
                                       f"evidence: /logs/{k}.log", "--to", "ideas", "--as", "flag", "--json"))["seq"]
            paths[n] = f"/logs/{k}.log"
        self.outcomes(*({"kind": "idea", "ledger": "cos-x", "seq": n, "cause": "board"} for n in paths))
        self.distill()
        # cos queue shows at most 4000 characters of a question: the ask covers the newest ideas whose lines fit with
        # the counts, the evidence of those it covers and the report's path.
        [ask] = self.asks()
        [covers] = self.asked()
        lines = ask["text"].splitlines()
        self.assertLessEqual(len(ask["text"]), 4000)
        self.assertLess(len(covers), 12)
        self.assertEqual(covers, tuple(sorted(paths)[-len(covers):]))
        self.assertEqual([line.split()[1] for line in lines[1:-2]], [f"#{n}" for n in covers])
        self.assertEqual(lines[-2], "evidence: " + " ".join(paths[n] for n in covers))
        self.assertRegex(lines[-1],
                         rf"^Ranked with the rest in {re.escape(str(self.state))}/distill/[0-9-]+\.suggestions\.md$")
        # Dropped, the ideas it left out bring paths it never showed: the next ask covers them first.
        self.decide(ask["n"], "approve", "drop: not worth a lead")
        self.distill()
        [next_] = self.asked()
        self.assertLessEqual(set(paths) - set(covers), set(next_))

    def test_an_evidence_path_shows_its_control_characters_escaped(self):
        path = self.tmp / "tab\there.log"
        path.write_text("boom\n")
        self.cause(self.idea("cos-a/lead-1", "cache the board", "--evidence", path.name), "slow-board")
        self.distill()
        [ask] = self.asks()
        shown = f"evidence: {str(path)!r}"
        self.assertIn(shown, ask["text"].splitlines())
        self.assertIn(f"   - {shown}", self.report().splitlines())
        self.assertNotIn("\t", ask["text"] + self.report())

    def test_a_row_whose_first_idea_alone_passes_cos_queues_whole_question_is_not_asked(self):
        paths = " ".join(f"/logs/{'d' * 100}/{k}.log" for k in range(40))
        big = json.loads(self.ledger("cos-x", "ask", "-", f"IDEA from cos-a/lead-1 (-) in /r @ - -: keep the logs\n"
                                     f"evidence: {paths}", "--to", "ideas", "--as", "flag", "--json"))["seq"]
        small = self.idea("cos-b/lead-2", "split the queue page", "--problem", "slow")
        # One slot: the first row, which no ask can show whole, leaves it to the next.
        self.queue(4)
        self.distill()
        self.assertEqual(list(self.asked()), [(small,)])
        self.assertIn(f"- note: cos-x #{big}: not asked: its first idea and evidence alone pass the 4000 characters cos "
                      "queue shows of a question", self.report())

    def test_an_ask_on_the_box_key_that_the_triage_never_filed_is_ignored(self):
        header = "IDEA from cos-a/lead-1 (-) in /r @ - -: "
        options = ("--option", "build: start a lead for it", "--option", "later: keep it in the box", "--option",
                   "drop: close it; to record why, reject with your reason instead")

        def idea(name):
            return json.loads(self.ledger(name, "ask", "-", f"{header}cache it\nproblem: slow", "--to", "ideas",
                                          "--as", "flag", "--json"))["seq"]

        def stray(name, task, covers, *args):
            return json.loads(self.ledger(name, "ask", task, "Rotate the logs?", "--to", "human", "--key",
                                          f"idea-ask:{name}:{covers}", *args, "--json"))["seq"]
        for name in ("on-a-task", "from-a-lead", "other-options", "before-its-ideas", "out-of-order", "repeated",
                     "zero-padded"):
            (self.state / name).mkdir()
            (self.state / name / "events.jsonl").write_text("")
        # Each covers ideas of its ledger but is no ask of the box's: a question on a task, one a lead asked, one with
        # other options, one keyed with ideas filed after it, and three keyed with ideas filed before it but not as the
        # box writes their key, in order and each once. Each row's two ideas keep its key from theirs.
        self.ledger("on-a-task", "new", "t1", "Logs")
        ideas, strays = {}, {}
        ideas["on-a-task"] = [idea("on-a-task"), idea("on-a-task")]
        strays["on-a-task"] = stray("on-a-task", "t1", ideas["on-a-task"][0], "--as", "driver", *options)
        ideas["from-a-lead"] = [idea("from-a-lead"), idea("from-a-lead")]
        strays["from-a-lead"] = stray("from-a-lead", "-", ideas["from-a-lead"][0], "--as", "lead-1", *options)
        ideas["other-options"] = [idea("other-options"), idea("other-options")]
        strays["other-options"] = stray("other-options", "-", ideas["other-options"][0], "--as", "driver", "--option",
                                        "yes", "--option", "no")
        strays["before-its-ideas"] = stray("before-its-ideas", "-", 2, "--as", "driver", *options)
        ideas["before-its-ideas"] = [idea("before-its-ideas"), idea("before-its-ideas")]
        for name, covers in (("out-of-order", "{1}+{0}"), ("repeated", "{0}+{0}+{1}"), ("zero-padded", "0{0}+{1}")):
            ideas[name] = [idea(name), idea(name)]
            strays[name] = stray(name, "-", covers.format(*ideas[name]), "--as", "driver", *options)
        self.outcomes(*({"kind": "idea", "ledger": name, "seq": n, "cause": "logs"}
                        for name, seqs in ideas.items() for n in seqs))
        # Seven rows, three asked a week.
        for _ in range(3):
            self.distill()
            self.week_on()
        for name, n in strays.items():
            with self.subTest(name=name):
                [ignored] = [a for a in self.asks(name) if a["n"] == n]
                self.assertEqual([a["key"] for a in self.asks(name) if a["n"] != n],
                                 [f"idea-ask:{name}:{'+'.join(map(str, ideas[name]))}"])
                self.assertIn(f"ask #{n} in {name} is keyed {ignored['key']} but is no ask of the box's: ignored",
                              self.report())

    def test_an_open_ask_on_the_box_key_that_names_no_ideas_is_ignored(self):
        n = self.idea("cos-a/lead-1", "cache the board", "--problem", "board took 9s")
        self.cause(n, "slow-board")
        stray = json.loads(self.ledger("cos-x", "ask", "-", "build it?", "--to", "human", "--as", "driver",
                                       "--key", "idea-ask:cos-x:stray", "--json"))["seq"]
        self.distill()
        self.assertEqual(sorted(self.asked()), [(n,)])
        [ask] = self.asked().values()
        self.assertIn(f"1. cos-x slow-board: asked (ask #{ask['n']})", self.report())
        self.assertIn(f"ask #{stray} in cos-x is keyed idea-ask:cos-x:stray but is no ask of the box's: ignored",
                      self.report())

    def test_a_run_that_fails_once_its_session_would_start_still_triages(self):
        n = self.idea("cos-a/lead-1", "cache the board", "--problem", "board took 9s")
        # The session fails: the run fails with its error, and asks about the box all the same.
        (self.tmp / "claude-exit").write_text("1")
        self.distill(code=1)
        self.assertEqual(list(self.asked()), [(n,)])
        self.assertEqual(self.report("log").splitlines()[-1], "distill: RuntimeError: the session exited 1")
        # So does a run that returns early: no cos source repo to run the session in.
        m = self.idea("cos-b/lead-2", "split the queue page", "--problem", "slow")
        self.assertIn("distill: no cos source repo at ", self.distill(env={"COS_SRC": str(self.tmp / "gone")}, code=1))
        self.assertEqual(sorted(self.asked()), [(n,), (m,)])
        # A triage that fails too leaves the run's own error standing, its own in the log before it.
        [suggestions] = (self.state / "distill").glob("????-??-??.suggestions.md")
        suggestions.unlink()
        suggestions.mkdir()
        self.distill(code=1)
        log = self.report("log").splitlines()
        self.assertEqual(log[-1], "distill: RuntimeError: the session exited 1")
        self.assertTrue(log[-2].startswith("distill: suggestion box: IsADirectoryError: "), log)

    def test_a_triage_that_fails_after_a_run_returned_its_failure_adds_no_notice(self):
        self.idea("cos-a/lead-1", "cache the board", "--problem", "board took 9s")
        self.distill()
        [suggestions] = (self.state / "distill").glob("????-??-??.suggestions.md")
        suggestions.unlink()
        suggestions.mkdir()
        # The window starts before the idea again: its session would start.
        (self.state / "distill/last").write_text("2020-01-01T00:00:00Z\n")
        gone = self.tmp / "gone"
        self.assertEqual(self.distill(env={"COS_SRC": str(gone)}, code=1),
                         f"distill: no cos source repo at {gone} (set COS_SRC)\n")
        self.assertTrue(self.report("log").splitlines()[-1].startswith("distill: suggestion box: IsADirectoryError: "))

    def test_an_empty_box_writes_its_report(self):
        self.assertTrue(self.distill().startswith("distill: no closed tasks since "))
        report = self.report()
        self.assertIn("## Open, ranked\n\n- none\n", report)
        self.assertIn("- 0 asks of at most 3: the box is empty", report)
        self.assertIn(f"- 0 open rows, 0 asks filed, 0 rows settled: {self.state}/distill/", self.report("md"))

    def test_a_dry_run_shows_the_triage_and_writes_nothing(self):
        dropped = self.idea("cos-a/lead-1", "cache the board", "--problem", "board took 9s")
        self.cause(dropped, "slow-board")
        self.distill()
        [ask] = self.asks()
        self.decide(ask["n"], "reject", "we have a cache")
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

    def test_a_dry_run_counts_the_slots_its_answers_would_free(self):
        n = self.idea("cos-a/lead-1", "cache the board", "--problem", "board took 9s")
        self.cause(n, "slow-board")
        self.distill()
        [ask] = self.asks()
        self.decide(ask["n"], "approve", "drop: not worth a lead", crash=True)
        self.cause(self.idea("cos-b/lead-2", "split the queue page", "--problem", "slow"), "queue-page")
        # cos queue lists the ask, decided but open, which a run answers before it counts the queue.
        self.queue(json.dumps([{"id": f"cos-x:ask:#{ask['n']}"}]))
        out = self.distill("--dry-run", env={"COS_QUEUE_MAX": "1"})
        self.assertIn(f"- would answer ask #{ask['n']} in cos-x from its decision", out)
        self.assertIn("- would ask: cos-x queue-page", out)


if __name__ == "__main__":
    unittest.main()
