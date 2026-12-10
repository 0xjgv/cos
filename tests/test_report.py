"""Covers cos report (cos/bin/report.py) run as the system python3 runs it, on a scratch ledger read through the
package's own `ledger`, scratch reviewer logs and a scratch lead transcript."""

import json
import os
import shlex
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "cos/bin/report.py"
UUID = "0b6f6c3e-1111-4222-8333-444455556666"
GONE = "9a9a9a9a-1111-4222-8333-444455556666"  # a conversation with no transcript on this machine
USAGE = "usage: cos report [--since <days>]\n"
ESC = "x\n\x1b[2J\u061c"
COMPARE = "https://github.com/acme/widgets/compare/main...feat#led/lima"  # a change key, and no PR


def pr(n):
    return f"https://github.com/acme/widgets/pull/{n}"


# (task, days ago, kind, fields of the event), in the order they happened.
EVENTS = [
    ("echo", 12, "new", {"title": "Echo"}),
    ("echo", 10, "set", {"fields": {"pr": pr(15), "state": "done"}}),
    ("india", 12, "new", {"title": "India"}),
    ("kilo", 12, "new", {"title": "Kilo"}),
    ("kilo", 10, "set", {"fields": {"pr": pr(20), "state": "done"}}),
    ("india", 9, "set", {"fields": {"repairs": pr(99)}}),  # set before the window, listed all the same
    ("alpha", 9, "new", {"title": "Alpha fix", "lead": "lead-a"}),
    ("alpha", 9, "say", {"text": "lesson: [stale-base] rebased too late"}),
    ("alpha", 9, "say", {"text": "open_risk: [design] cap reached"}),  # not counted, listed under hotel's repair
    ("charlie", 8, "new", {"title": "Charlie"}),
    ("delta", 8, "new", {"title": "Delta"}),
    ("delta", 6, "set", {"fields": {"pr": pr(14), "state": "done"}}),
    ("delta", 6, "say", {"text": "lesson: [docs](https://x) plain words, a link and no class"}),
    ("bravo", 5, "new", {"title": f"Ship {ESC}"}),
    ("charlie", 5, "set", {"fields": {"pr": pr(13), "lead_conversation": f"claude-code:{GONE}"}}),
    ("charlie", 4, "set", {"fields": {"state": "done"}}),
    ("charlie", 4, "say", {"text": "lesson: [stale-base] base moved"}),
    ("charlie", 4, "say", {"text": "lesson: [stale-base] base moved again"}),
    ("alpha", 3, "set", {"fields": {"pr": pr(11), "lead_conversation": f"claude-code:{UUID}"}}),
    ("foxtrot", 3, "new", {"title": "Foxtrot"}),
    ("golf", 3, "new", {"title": "Golf"}),
    ("hotel", 3, "new", {"title": "Hotel"}),
    ("juliet", 3, "new", {"title": "Juliet"}),
    ("lima", 3, "new", {"title": "Lima"}),
    ("lima", 3, "set", {"fields": {"pr": COMPARE, "state": "done"}}),  # done on a change key, which is no PR
    ("kilo", 4, "set", {"fields": {"state": "active"}}),
    ("kilo", 3, "set", {"fields": {"pr": pr(21), "state": "done"}}),  # reopened, then merged on another PR
    ("echo", 3, "say", {"text": "note: still watching"}),  # its updated falls in the window, its merge before it
    ("echo", 3, "set", {"fields": {"state": "done"}}),  # a repeated done is no second merge
    ("echo", 3, "set", {"fields": {"state": "active"}}),
    ("echo", 3, "set", {"fields": {"state": "done"}}),  # nor is a reopened task closed again on its PR
    ("alpha", 2, "set", {"fields": {"state": "done"}}),
    ("alpha", 2, "say", {"text": "lesson: [missed-caller] grep every caller"}),
    ("foxtrot", 2, "set", {"fields": {"state": "done"}}),
    ("foxtrot", 2, "say", {"text": "lesson: no slug here"}),
    ("foxtrot", 2, "say", {"text": "lesson: see [docs] for details"}),
    ("golf", 2, "set", {"fields": {"pr": pr(17), "state": "done"}}),
    ("golf", 2, "set", {"fields": {"state": "active"}}),
    ("golf", 2, "set", {"fields": {"state": "dropped"}}),  # done in the window, then dropped
    ("golf", 2, "say", {"text": "decision: [missed-caller] not a lesson"}),
    ("bravo", 1, "set", {"fields": {"pr": pr(12), "state": "done"}}),
    ("bravo", 1, "say", {"text": f"lesson: [missed-caller] {ESC}"}),
    ("hotel", 1, "set", {"fields": {"repairs": "https://github.com/Acme/Widgets/pull/11"}}),
    ("juliet", 1, "set", {"fields": {"repairs": COMPARE}}),
    ("hotel", 1, "say", {"text": "lesson: [handoff]"}),
    ("juliet", 1, "say", {"text": "lesson: [handoff]"}),
    ("alpha", 1, "say", {"text": f"open_risk: [design] {ESC}"}),
    ("alpha", 1, "say", {"text": "send-back: [typo] x"}),  # an unknown origin, and no open_risk under hotel
    *[("bravo", 1, "say", {"text": "open_risk: [design] retry"})] * 3,
    ("bravo", 1, "say", {"text": "open_risk: [constructed] fixture"}),
    ("bravo", 1, "say", {"text": "open_risk: no origin here"}),
    ("bravo", 1, "say", {"text": "open_risk: [later] an unknown origin"}),
    *[("charlie", 1, "say", {"text": "open_risk: [fix-induced] round two"})] * 2,
    *[("charlie", 1, "say", {"text": "send-back: [inherited] on main"})] * 6,
    ("charlie", 1, "say", {"text": "send-back: [reviewer-wrong] not a defect"}),
    *[("delta", 1, "say", {"text": "send-back: [brief-gap] scope"})] * 3,
    *[("delta", 1, "say", {"text": "send-back: [design] shape"})] * 5,
]

# Each teammate's log: alpha 3 + 2, bravo 1 + 1, charlie 1, delta 0 from the reviewer logs.
LOGS = {
    "reviewer": [{"from": "alpha", "outcome": "answered"}] * 3 + [
        {"from": "alpha", "outcome": "lesson"}, {"from": "bravo", "outcome": "answered"},
        {"from": "charlie", "outcome": "error"}, {"outcome": "tidy"}, {"from": "echo", "outcome": "answered"}],
    "reviewer-g": [{"from": "alpha", "outcome": "answered"}] * 2 + [
        {"from": "bravo via other-machine", "outcome": "answered"}, {"from": "golf", "outcome": "answered"}]
    + [{"from": "kilo", "outcome": "answered"}] * 3,
    "design-advisor": [{"from": "delta", "outcome": "answered"}] * 4,
    "reviewers": [{"from": "charlie", "outcome": "answered"}] * 5,
}

A = {"input_tokens": 1_000_000, "cache_creation_input_tokens": 400_000, "cache_read_input_tokens": 0,
     "output_tokens": 0}  # 1.5M units
B = {"input_tokens": 0, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 1_000_000,
     "output_tokens": 100_000}  # 0.6M units
A_LAST = {**A, "output_tokens": 100_000}  # msg_a's last streamed record, 2.0M units, the one that counts

EXPECTED = """\
cos report: ledger led, the last 7 days
merged: 5 tasks
  delta https://github.com/acme/widgets/pull/14 Delta
  charlie https://github.com/acme/widgets/pull/13 Charlie
  kilo https://github.com/acme/widgets/pull/21 Kilo
  alpha https://github.com/acme/widgets/pull/11 Alpha fix
  bravo https://github.com/acme/widgets/pull/12 "Ship x\\n\\u001b[2J\\u061c"
reviewer asks per merged task: median 2, max 5
  alpha 5
  kilo 3
  bravo 2
tokens per merged task (input x1, cache write x1.25, cache read x0.1, output x5): median 2.6M, max 2.6M
  alpha 2.6M
  not in reach: bravo, charlie, delta, kilo
lessons: 9 recorded, 3 with no class
  [handoff] on 2 tasks: hotel, juliet
    hotel: [handoff]
    juliet: [handoff]
  [missed-caller] on 2 tasks: alpha, bravo
    alpha: [missed-caller] grep every caller
    bravo: "[missed-caller] x\\n\\u001b[2J\\u061c"
findings by origin: 9 left open, 16 sent back, 3 with no or an unknown origin
  brief-gap: 0 open, 3 sent back
  design: 4 open, 5 sent back
  fix-induced: 2 open, 0 sent back
  inherited: 0 open, 6 sent back
  constructed: 1 open, 0 sent back
  reviewer-wrong: 0 open, 1 sent back
repairs: 3 tasks
  hotel repairs https://github.com/Acme/Widgets/pull/11, built by alpha
    alpha left open: [design] cap reached
    alpha left open: "[design] x\\n\\u001b[2J\\u061c"
  india repairs https://github.com/acme/widgets/pull/99, built by no task on this ledger
  juliet repairs https://github.com/acme/widgets/compare/main...feat#led/lima, no PR URL
"""


def lines(path, records):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in records))


def snapshot(*roots):
    """(path, bytes or None for a folder, mtime_ns) of every file and folder under roots, but skip/: macOS's python3
    caches its own startup modules in HOME/Library before any line of the script runs."""
    found = []
    for root, skip in roots:
        for top, dirs, files in os.walk(root):
            if top == str(root):
                dirs[:] = [d for d in dirs if d != skip]
            found.append((top, None, os.stat(top).st_mtime_ns))
            found += [(p, Path(p).read_bytes(), os.stat(p).st_mtime_ns) for p in (os.path.join(top, f) for f in files)]
    return sorted(found)


class Report(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="cos-report-"))
        self.addCleanup(subprocess.run, ["rm", "-rf", str(self.tmp)])
        self.state, self.home, bin_dir = self.tmp / "state", self.tmp / "home", self.tmp / "bin"
        self.led = self.state / "led"
        for d in (self.led, self.home, bin_dir):
            d.mkdir(parents=True)
        code = (f"import sys; sys.path.insert(0, {str(ROOT)!r}); from cos.ledger.cli import main; "
                "sys.exit(main())")
        ledger = bin_dir / "ledger"
        ledger.write_text(f"#!/bin/sh\nexport PYTHONPYCACHEPREFIX={shlex.quote(str(self.state / 'pycache'))}\nexec {shlex.quote(sys.executable)} -c {shlex.quote(code)} \"$@\"\n")
        ledger.chmod(0o755)
        # The runner's closed Restate ports, Reason path and TMPDIR stay, so a network call would fail here too.
        kept = ("TMPDIR", "COS_RESTATE_INGRESS", "COS_RESTATE_ADMIN", "REASON_NETWORK")
        self.env = {**{k: os.environ[k] for k in kept if k in os.environ}, "PATH": f"{bin_dir}:{os.environ['PATH']}",
                    "HOME": str(self.home), "LEDGER_DIR": str(self.led), "COS_STATE": str(self.state)}
        now = time.time()
        lines(self.led / "events.jsonl", [
            {"v": 3, "seq": seq, "actor": "driver", "task": task, "kind": kind,
             "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now - days * 86400)), **fields}
            for seq, (task, days, kind, fields) in enumerate(EVENTS, 1)])
        for name, records in LOGS.items():
            lines(self.log(name), [{"time": "2026-12-01T00:00:00Z", "question": "q", **r} for r in records])
        main = self.home / ".claude/projects/p" / f"{UUID}.jsonl"
        lines(main, [{"type": "assistant", "message": {"id": "msg_a", "usage": A}},
                     {"type": "assistant", "message": {"id": "msg_a", "usage": A_LAST}},
                     {"type": "user", "message": {"role": "user", "content": "go"}}])
        lines(main.with_suffix("") / "subagents/a.jsonl", [{"message": {"id": "msg_b", "usage": B}},
                                                           {"message": {"id": "msg_a", "usage": A}}])

        (self.state / "teammates/reviewer-alias").symlink_to("reviewer")  # one log under two names counts once
        (self.state / "teammates/reviewer-notes.md").write_text("a file beside the logs is no log\n")

    def log(self, name):
        return self.state / "teammates" / name / "requests.jsonl"

    def run_report(self, *args, **env):
        return subprocess.run(["python3", str(REPORT), *args], capture_output=True, text=True,
                              env={**self.env, **env}, stdin=subprocess.DEVNULL, timeout=120)

    def test_the_ledger_sees_the_scratch_events(self):
        tasks = json.loads(subprocess.run(["ledger", "board", "--all", "--json"], capture_output=True, text=True,
                                          env=self.env, check=True).stdout)["tasks"]
        self.assertEqual(len(tasks), len({e[0] for e in EVENTS}))

    def test_the_report_of_the_last_7_days(self):
        done = self.run_report()
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertEqual(done.stdout, EXPECTED)

    def test_same_inputs_give_the_same_output(self):
        first, second = self.run_report(), self.run_report()
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual((first.returncode, first.stdout, first.stderr),
                         (second.returncode, second.stdout, second.stderr))

    def test_it_writes_nothing(self):
        (self.home / "Library").mkdir()  # where python3 caches its startup modules, which snapshot leaves out
        before = snapshot((self.state, None), (self.home, "Library"))
        self.assertEqual(self.run_report().returncode, 0)
        self.assertEqual(snapshot((self.state, None), (self.home, "Library")), before)

    def test_outside_text_prints_escaped_on_one_line(self):
        out = self.run_report().stdout
        self.assertIn('  bravo https://github.com/acme/widgets/pull/12 "Ship x\\n\\u001b[2J\\u061c"\n', out)
        self.assertIn('    bravo: "[missed-caller] x\\n\\u001b[2J\\u061c"\n', out)
        self.assertEqual([c for c in out if not c.isprintable() and c != "\n"], [])

    def test_a_window_with_no_finding_prints_all_six_origins_at_zero(self):
        lines(self.led / "events.jsonl", [
            {"v": 3, "seq": 1, "actor": "driver", "task": "mike", "kind": "new", "title": "Mike", "at": "2026-01-01T00:00:00Z"},
            {"v": 3, "seq": 2, "actor": "driver", "task": "mike", "kind": "say", "text": "lesson: [x] y",
             "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}])
        out = self.run_report().stdout
        self.assertIn("lessons: 1 recorded, 0 with no class\nfindings by origin: 0 left open, 0 sent back, 0 with no or an "
                      "unknown origin\n" + "".join(f"  {o}: 0 open, 0 sent back\n" for o in (
                          "brief-gap", "design", "fix-induced", "inherited", "constructed", "reviewer-wrong"))
                      + "repairs: 0 tasks\n", out)

    def test_since_widens_the_window(self):
        done = self.run_report("--since", "30")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.splitlines()[:9], [
            "cos report: ledger led, the last 30 days",
            "merged: 6 tasks",
            "  echo https://github.com/acme/widgets/pull/15 Echo",
            "  delta https://github.com/acme/widgets/pull/14 Delta",
            "  charlie https://github.com/acme/widgets/pull/13 Charlie",
            "  kilo https://github.com/acme/widgets/pull/21 Kilo",
            "  alpha https://github.com/acme/widgets/pull/11 Alpha fix",
            '  bravo https://github.com/acme/widgets/pull/12 "Ship x\\n\\u001b[2J\\u061c"',
            "reviewer asks per merged task: median 1.5, max 5"])  # six tasks: the mean of the middle two

    def test_a_folder_with_no_ledger_exits_1(self):
        empty = self.tmp / "empty"
        empty.mkdir()
        done = self.run_report(LEDGER_DIR=str(empty))
        self.assertEqual((done.returncode, done.stdout, done.stderr),
                         (1, "", f"cos report: no ledger at {empty}: it holds no events.jsonl\n"))

    def test_a_ledger_that_fails_exits_1_with_its_error(self):
        with open(self.led / "events.jsonl", "r+") as fh:
            body = fh.read()
            fh.seek(0)
            fh.write("not json\n" + body)
        done = self.run_report()
        self.assertEqual((done.returncode, done.stdout), (1, ""))
        self.assertTrue(done.stderr.startswith("cos report: ledger board --all failed: "), done.stderr)
        self.assertIn("malformed line 1", done.stderr)

    def test_a_reviewer_log_line_that_is_no_json_object_is_named_and_the_rest_counted(self):
        with open(self.log("reviewer-g"), "a") as fh:
            fh.write("{torn\n")
        done = self.run_report()
        self.assertEqual(done.returncode, 1)
        self.assertEqual(done.stdout, EXPECTED)
        self.assertEqual(done.stderr,
                         f"cos report: {self.log('reviewer-g')}: 1 lines skipped, each no JSON object\n")

    @unittest.skipIf(os.geteuid() == 0, "root reads a file whatever its mode")
    def test_an_unreadable_reviewer_log_is_named_with_its_cause(self):
        log = self.log("reviewer")
        log.chmod(0)
        self.addCleanup(log.chmod, 0o644)
        done = self.run_report()
        self.assertEqual(done.returncode, 1)
        self.assertIn("reviewer asks per merged task (1 logs unread): median 1, max 3\n  kilo 3\n  alpha 2\n  bravo 1\n",
                      done.stdout)
        self.assertEqual(done.stderr, f"cos report: {log}: [Errno 13] Permission denied: '{log}'\n")

    def test_a_state_root_with_no_reviewer_log_is_named_escaped(self):
        state = self.tmp / "s\nx\x1b[2J"
        done = self.run_report(COS_STATE=str(state))
        self.assertIn(f"reviewer asks per merged task: no reviewer log under {json.dumps(str(state / 'teammates'))}\n",
                      done.stdout)

    def test_a_file_where_the_subagents_folder_would_be_means_no_subagents(self):
        subagents = self.home / ".claude/projects/p" / UUID / "subagents"
        for f in subagents.iterdir():
            f.unlink()
        subagents.rmdir()
        subagents.write_text("not a folder\n")
        done = self.run_report()
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertIn("\n  alpha 2.0M\n", done.stdout)  # the lead's own transcript, msg_a at its last record

    @unittest.skipIf(os.geteuid() == 0, "root reads a file whatever its mode")
    def test_an_unlistable_subagents_folder_is_named_and_its_tokens_left_out(self):
        subagents = self.home / ".claude/projects/p" / UUID / "subagents"
        for folder in (subagents, subagents.parent):  # the folder itself, then the parent that holds it
            folder.chmod(0)
            try:
                done = self.run_report()
            finally:
                folder.chmod(0o755)
            self.assertEqual(done.returncode, 1, folder)
            self.assertIn("  not in reach: alpha, bravo, charlie, delta, kilo\n", done.stdout)
            self.assertEqual(done.stderr, f"cos report: {subagents}: [Errno 13] Permission denied: '{subagents}'\n")

    @unittest.skipIf(os.geteuid() == 0, "root reads a file whatever its mode")
    def test_no_readable_reviewer_log_prints_no_counts(self):
        for name in ("reviewer", "reviewer-g"):
            self.log(name).chmod(0)
            self.addCleanup(self.log(name).chmod, 0o644)
        done = self.run_report()
        self.assertEqual(done.returncode, 1)
        self.assertIn("\nreviewer asks per merged task: not counted, 2 logs unread\ntokens", done.stdout)

    def append(self, *events):
        """Append (task, days ago, kind, fields) events to the scratch ledger after its last."""
        head = len((self.led / "events.jsonl").read_text().splitlines())
        with open(self.led / "events.jsonl", "a") as fh:
            for seq, (task, days, kind, fields) in enumerate(events, head + 1):
                at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - days * 86400))
                fh.write(json.dumps({"v": 3, "seq": seq, "actor": "driver", "task": task, "kind": kind, "at": at,
                                     **fields}) + "\n")

    def test_a_merge_dates_by_the_done_its_current_pr_was_set_for(self):
        # mike: its pr cleared before a done 10 days ago, then set again and done yesterday, merged yesterday;
        # november: done 10 days ago, its pr set only today, so no done holds its PR: named, its merge time unknown.
        self.append(("mike", 12, "new", {"title": "Mike"}), ("mike", 11, "set", {"fields": {"pr": pr(40), "state": "active"}}),
                    ("mike", 11, "set", {"fields": {"pr": ""}}), ("mike", 10, "set", {"fields": {"state": "done"}}),
                    ("mike", 2, "set", {"fields": {"state": "active", "pr": pr(40)}}),
                    ("mike", 1, "set", {"fields": {"state": "done"}}),
                    ("november", 12, "new", {"title": "November"}),
                    ("november", 11, "set", {"fields": {"state": "active"}}),
                    ("november", 10, "set", {"fields": {"state": "done"}}),
                    ("november", 0, "set", {"fields": {"pr": pr(41)}}),
                    # oscar: done and given its PR before the window, a note today: an old merge, left out quietly.
                    ("oscar", 20, "new", {"title": "Oscar"}), ("oscar", 19, "set", {"fields": {"state": "active"}}),
                    ("oscar", 18, "set", {"fields": {"state": "done"}}),
                    ("oscar", 17, "set", {"fields": {"pr": pr(42)}}),
                    ("oscar", 0, "say", {"text": "note: closed long ago"}),
                    ("oscar", 0, "set", {"fields": {"state": "done", "pr": pr(42)}}))  # a repeat changes nothing
        done = self.run_report()
        self.assertEqual(done.returncode, 1)
        self.assertIn("merged: 6 tasks, and 1 done whose merge time is unknown: november\n", done.stdout)
        self.assertIn("  mike https://github.com/acme/widgets/pull/40 Mike\n", done.stdout)
        self.assertEqual(done.stderr, f"cos report: ledger show november holds no move into done while its pr was "
                                      f"{pr(41)}, so its merge time is unknown\n")

    def test_a_task_named_as_an_inbox_item_is_named_and_left_unknown(self):
        ask = subprocess.run(["ledger", "ask", "juliet", "q", "--to", "human", "--as", "driver", "--json"], capture_output=True, text=True,
                             env=self.env)
        self.assertEqual(ask.returncode, 0, ask.stderr + ask.stdout)
        item = json.loads(ask.stdout)["seq"]
        at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        with open(self.led / "events.jsonl", "a") as fh:
            for seq, (kind, fields) in enumerate((("new", {"title": "Digits", "lead": None}),
                                                  ("set", {"fields": {"pr": pr(31), "state": "done"}})), item + 1):
                fh.write(json.dumps({"v": 3, "seq": seq, "actor": "driver", "task": str(item), "kind": kind, "at": at,
                                     **fields}) + "\n")
        done = self.run_report()
        self.assertEqual(done.returncode, 1)
        self.assertIn(f"merged: 5 tasks, and 1 done whose merge time is unknown: {item}\n", done.stdout)
        self.assertEqual(done.stderr, f"cos report: ledger show {item} names no task {item}, so its merge time is unknown\n")

    def test_a_task_whose_history_names_something_else_is_named_and_left_unknown(self):
        # A task named all digits: ledger show 123 reads it as inbox item #123, which does not exist.
        n = len(EVENTS)
        at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        with open(self.led / "events.jsonl", "a") as fh:
            for seq, (kind, fields) in enumerate((("new", {"title": "Digits", "lead": None}),
                                                  ("set", {"fields": {"pr": pr(30), "state": "done"}})), n + 1):
                fh.write(json.dumps({"v": 3, "seq": seq, "actor": "driver", "task": "123", "kind": kind, "at": at,
                                     **fields}) + "\n")
        done = self.run_report()
        self.assertEqual(done.returncode, 1)
        self.assertIn("merged: 5 tasks, and 1 done whose merge time is unknown: 123\n", done.stdout)
        self.assertTrue(done.stderr.startswith("cos report: ledger show 123 failed: "), done.stderr)

    def test_usage_errors_exit_2(self):
        for args in (["--since", "0"], ["--since", "x"], ["--since"], ["--since", "7", "extra"], ["extra"]):
            done = self.run_report(*args)
            self.assertEqual((done.returncode, done.stdout, done.stderr), (2, "", USAGE), args)


if __name__ == "__main__":
    unittest.main()
