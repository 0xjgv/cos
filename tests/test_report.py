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

import stubs

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "cos/bin/report.py"
UUID = "0b6f6c3e-1111-4222-8333-444455556666"
GONE = "9a9a9a9a-1111-4222-8333-444455556666"  # a conversation with no transcript on this machine
USAGE = "usage: cos report [--since <days> | --all]\n"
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
outcomes: acme/widgets, every merged PR on this ledger, not scanned: no clone known
  6 merged: 1 escaped, 5 not scanned
  alpha https://github.com/acme/widgets/pull/11 escaped: repaired by hotel
improvement opportunities:
  acme/widgets: 5 merged, incomplete outcome coverage 5/5
    [missed-caller] 2/5 affected, confirmed escapes 0
      tasks: alpha, bravo
      human asks 0 on 0/2 tasks
      weighted tokens median 2.6M (1/2 tasks)
      no intervention recorded
    [stale-base] 2/5 affected, confirmed escapes 0
      tasks: alpha, charlie
      human asks 0 on 0/2 tasks
      weighted tokens median 2.6M (1/2 tasks)
      no intervention recorded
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
        stubs.link(bin_dir / "ledger",
                   f"#!/bin/sh\n[ -z \"${{LEDGER_PYCACHE-}}\" ] || export PYTHONPYCACHEPREFIX=\"$LEDGER_PYCACHE\"\n"
                   f"exec {shlex.quote(sys.executable)} -c {shlex.quote(code)} \"$@\"\n")
        # The runner's Reason path and TMPDIR stay, so a network call would fail here too.
        kept = ("TMPDIR", "REASON_NETWORK")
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
        self.assertEqual(self.run_report(LEDGER_PYCACHE=str(self.state / "pycache")).returncode, 0)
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


BASELINE = "a123456"
CANDIDATE = "b234567"
BASE_TERMS = "1" * 16
CANDIDATE_TERMS = "2" * 16


class Comparisons(unittest.TestCase):
    run_report, append, log = Report.run_report, Report.append, Report.log

    def setUp(self):
        Report.setUp(self)
        (self.led / "events.jsonl").write_text("")

    def create(self, task, number, build=None, *, days=3, terms=BASE_TERMS, earlier=None, repo="widgets", **fields):
        url = f"https://github.com/acme/{repo}/pull/{number}"
        self.append((task, days + 1, "new", {"title": task}))
        if earlier is not None:
            self.append((task, days + 1, "set", {"fields": earlier}))
        if build is not None:
            self.append((task, days + 1, "set", {"fields": {
                "cos_build": build, "terms_digest": terms, "state": "active", "model": "claude-base", "effort": "low",
                "launch_pending": ""}}))
        self.append((task, days, "set", {"fields": {"pr": url, "state": "done", **fields}}))
        return url

    def declare(self, value=None):
        self.append(("compare", 0, "new", {"title": "Compare builds"}))
        setting = f"intervention=missed-caller:{BASELINE}:{CANDIDATE}" if value is None else f"intervention={value}"
        done = subprocess.run(["ledger", "set", "compare", setting], env=self.env, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_build_comparison_is_per_repo_and_uses_history_at_merge(self):
        original = self.create("original", 31, BASELINE, earlier={
            "launch_pending": f"{BASELINE} {BASE_TERMS}", "lead_conversation": f"claude-code:{UUID}", "state": "active"})
        self.create("second", 32, BASELINE)
        self.create("candidate", 33, CANDIDATE, terms=CANDIDATE_TERMS)
        repair = self.create("unclassified", 34, CANDIDATE, terms=CANDIDATE_TERMS)
        self.create("legacy", 35)
        self.create("mixed", 36, CANDIDATE, terms=CANDIDATE_TERMS, earlier={
            "cos_build": BASELINE, "terms_digest": BASE_TERMS, "state": "active"})
        self.create("partial", 37, CANDIDATE, terms=CANDIDATE_TERMS, earlier={"state": "active"})
        self.create("dirty", 38, BASELINE + "-dirty")
        self.create("prefix", 39, BASELINE + "d")
        self.create("gadget", 40, CANDIDATE, terms=CANDIDATE_TERMS, repo="gadgets")
        self.create("old", 41, BASELINE, days=8)
        self.create("legacy-todo", 42, CANDIDATE, earlier={"lead_conversation": f"claude-code:{GONE}"})
        self.create("pending", 43, BASELINE, launch_pending=f"{CANDIDATE} {CANDIDATE_TERMS}")
        self.append(
            ("original", 2, "set", {"fields": {"cos_build": CANDIDATE, "terms_digest": CANDIDATE_TERMS, "model": "later"}}),
            ("original", 1, "say", {"text": "lesson: [missed-caller] first occurrence"}),
            ("original", 1, "say", {"text": "lesson: [missed-caller] same task"}),
            ("candidate", 1, "say", {"text": f"outcome: [missed-caller] {original} later repair seen on another task"}),
            ("candidate", 1, "say", {"text": f"outcome: [clean] {pr(33)} no escaped defect"}),
            ("gadget", 1, "say", {"text": "lesson: [missed-caller] separate repo"}),
            ("compare-fix", 1, "new", {"title": "Repair"}),
            ("compare-fix", 1, "set", {"fields": {"repairs": repair}}),
        )
        self.declare()
        done = self.run_report()
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertIn(f"  original cos_build={BASELINE} terms_digest={BASE_TERMS} model=claude-base effort=low", done.stdout)
        self.assertIn("  pending excluded from build comparisons: untracked\n", done.stdout)
        self.assertNotIn(f"  candidate {pr(33)} escaped:", done.stdout)
        self.assertIn(f"""\
intervention: compare [missed-caller], merged tasks in this report
  acme/gadgets
    baseline {BASELINE}: 0 merged
      no comparison data
    candidate {CANDIDATE}: 1 merged: gadget
      [missed-caller] lessons 1/1, confirmed escapes 0/1, all known escapes 0/1, incomplete outcome coverage 1/1
      human asks 0 on 0/1 tasks
      weighted tokens median unavailable (0/1 tasks)
    excluded: 0 untracked, 0 mixed, 0 unknown build, 0 other build
  acme/widgets
    baseline {BASELINE}: 2 merged: original, second
      [missed-caller] lessons 1/2, confirmed escapes 1/2, all known escapes 1/2, incomplete outcome coverage 2/2
      human asks 0 on 0/2 tasks
      weighted tokens median 2.6M (1/2 tasks)
    candidate {CANDIDATE}: 2 merged: candidate, unclassified
      [missed-caller] lessons 0/2, confirmed escapes 0/2, all known escapes 1/2, incomplete outcome coverage 2/2
      human asks 0 on 0/2 tasks
      weighted tokens median unavailable (0/2 tasks)
    excluded: 4 untracked, 1 mixed, 1 unknown build, 1 other build
""", done.stdout)

    def test_attribution_escapes_outside_fields_and_prints_without_interventions(self):
        self.create("launch", 31, BASELINE, terms="unknown", earlier={"model": "ignored"})
        # A distinct launch with outside text, such as a tool or editor wrote it.
        self.append(("escaped", 4, "new", {"title": "Escape test"}),
                    ("escaped", 3, "set", {"fields": {
                        "cos_build": ESC, "terms_digest": ESC, "model": ESC, "effort": ESC, "harness": ESC}}),
                    ("escaped", 2, "set", {"fields": {"state": "done", "pr": pr(32)}}))
        done = self.run_report()
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertIn(f"  launch cos_build={BASELINE} terms_digest=unknown model=claude-base effort=low", done.stdout)
        escaped = '"x\\n\\u001b[2J\\u061c"'
        self.assertIn(f"  escaped cos_build={escaped} terms_digest={escaped} model={escaped} effort={escaped} "
                      f"harness={escaped}", done.stdout)
        self.assertEqual([c for c in done.stdout if not c.isprintable() and c != "\n"], [])

    def test_invalid_declarations_fail_with_their_task_and_reason(self):
        self.declare(f"clean:{BASELINE}:{CANDIDATE}")
        self.append(("equal-version", 0, "new", {"title": "Equal builds"}),
                    ("equal-version", 0, "set", {"fields": {"intervention": f"missed-caller:{BASELINE}:{BASELINE}"}}),
                    ("dirty-version", 0, "new", {"title": "Dirty build"}),
                    ("dirty-version", 0, "set", {"fields": {"intervention": f"missed-caller:{BASELINE}-dirty:{CANDIDATE}"}}))
        done = self.run_report()
        self.assertEqual(done.returncode, 1, done.stderr)
        for task in ("compare", "equal-version", "dirty-version"):
            self.assertIn(f"intervention on {task} takes <class>:<baseline-build>:<candidate-build>", done.stderr)

    def test_no_merged_tasks_have_no_comparison_data(self):
        self.create("old", 31, BASELINE, days=8)
        self.declare()
        done = self.run_report()
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertIn("intervention: compare [missed-caller], merged tasks in this report\n"
                      "  no merged tasks in this period\n", done.stdout)

    def test_an_untracked_repo_has_exclusions_even_without_comparison_data(self):
        self.create("old", 31)
        self.declare()
        done = self.run_report()
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertIn("  old excluded from build comparisons: untracked\n", done.stdout)
        self.assertIn(f"    candidate {CANDIDATE}: 0 merged\n      no comparison data\n"
                      "    excluded: 1 untracked, 0 mixed, 0 unknown build, 0 other build\n", done.stdout)

    def test_comparisons_select_by_merge_date_and_include_earlier_lessons(self):
        task = "long-task"
        self.append((task, 20, "new", {"title": "Long task"}),
                    (task, 19, "set", {"fields": {"cos_build": BASELINE, "terms_digest": BASE_TERMS, "state": "active"}}),
                    (task, 10, "say", {"text": "lesson: [missed-caller] outside the merge window"}),
                    (task, 1, "set", {"fields": {"pr": pr(31), "state": "done"}}))
        self.declare()
        done = self.run_report()
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertIn("\nlessons: 0 recorded", done.stdout)
        self.assertIn(f"    baseline {BASELINE}: 1 merged: {task}\n      [missed-caller] lessons 1/1", done.stdout)

    def test_only_asks_to_the_human_through_merge_count(self):
        task = "asker"
        self.append((task, 4, "new", {"title": "Task with asks"}),
                    (task, 3, "set", {"fields": {"cos_build": BASELINE, "terms_digest": BASE_TERMS, "state": "active"}}),
                    (task, 2, "ask", {"to": "human", "text": "first human ask"}),
                    (task, 2, "ask", {"to": "driver", "text": "chief ask"}),
                    (task, 2, "ask", {"to": "human", "text": "second human ask"}),
                    (task, 1, "set", {"fields": {"pr": pr(31), "state": "done"}}),
                    (task, 0, "ask", {"to": "human", "text": "after merge"}))
        self.declare()
        done = self.run_report()
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertIn("      human asks 2 on 1/1 tasks\n", done.stdout)

    def test_opportunities_use_distinct_tasks_and_builds_in_each_repo(self):
        base = pr(31)
        for task, url, conv in (("base-run", base, UUID), ("base-clean", pr(34), GONE)):
            self.append((task, 9, "new", {"title": task}),
                        (task, 9, "set", {"fields": {"state": "active", "cos_build": BASELINE,
                                                   "lead_conversation": f"claude-code:{conv}"}}),
                        (task, 6, "ask", {"to": "human", "text": "Count for the affected task only"}),
                        (task, 3, "set", {"fields": {"state": "done", "pr": url}}))
        self.create("candidate-run", 32, CANDIDATE)
        self.append(("legacy", 9, "new", {"title": "Legacy"}),
                    ("legacy", 8, "say", {"text": "lesson: [missed-caller] old launch and lesson before the window"}),
                    ("legacy", 3, "set", {"fields": {"state": "done", "pr": pr(33)}}))
        self.create("gadget-a", 35, repo="gadgets")
        self.create("gadget-b", 36, repo="gadgets")
        self.create("previous", 37, days=8)
        self.append(
            ("base-run", 2, "say", {"text": "lesson: [missed-caller] first note on the same task"}),
            ("base-run", 1, "say", {"text": "lesson: [missed-caller] second note on the same task"}),
            ("candidate-run", 1, "say", {"text": f"outcome: [missed-caller] {base} belongs to base-run"}),
            ("base-run", 0, "ask", {"to": "human", "text": "Ignore this post-merge ask"}),
            ("base-clean", 1, "say", {"text": f"outcome: [clean] {pr(34)} no escaped defect"}),
            ("legacy", 1, "say", {"text": "outcome: [reverted] 1234 confirmed on one task"}),
            ("candidate-run", 1, "say", {"text": "outcome: [reverted] 5678 confirmed on another task"}),
            ("base-clean", 1, "say", {"text": "lesson: [split] one per repo"}),
            ("gadget-a", 1, "say", {"text": "lesson: [split] one per repo"}),
            ("base-clean", 1, "say", {"text": "lesson: [historic-only] one inside merge window"}),
            ("previous", 1, "say", {"text": "lesson: [historic-only] one outside merge window"}),
            ("candidate-run", 1, "say", {"text": "lesson: [duplicate-only] same task"}),
            ("candidate-run", 1, "say", {"text": "lesson: [duplicate-only] same task again"}),
            *[(t, 1, "say", {"text": "lesson: [frequent] thrice without an escape"})
              for t in ("base-clean", "candidate-run", "legacy")],
            *[(t, 1, "say", {"text": "lesson: [early] sort after a more frequent class with no escapes"})
              for t in ("base-clean", "legacy")],
            *[(t, 1, "say", {"text": "lesson: [clean] reserved"}) for t in ("base-run", "legacy")],
            *[(t, 1, "say", {"text": "lesson: [missed-caller] also happens in gadgets"}) for t in ("gadget-a", "gadget-b")],
        )
        self.declare()
        self.append(("second-fix", 1, "new", {"title": "Another attempt"}),
                    ("second-fix", 1, "set", {"fields": {"intervention": f"missed-caller:{BASELINE}:{CANDIDATE}f"}}))
        done = self.run_report()
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        header = "improvement opportunities:\n"
        self.assertIn(header, done.stdout)
        self.assertEqual(done.stdout.split(header)[1], f"""\
  acme/gadgets: 2 merged, incomplete outcome coverage 2/2
    [missed-caller] 2/2 affected, confirmed escapes 0
      tasks: gadget-a, gadget-b
      human asks 0 on 0/2 tasks
      weighted tokens median unavailable (0/2 tasks)
      intervention compare: baseline {BASELINE} no data, candidate {CANDIDATE} no data
      intervention second-fix: baseline {BASELINE} no data, candidate {CANDIDATE}f no data
  acme/widgets: 4 merged, incomplete outcome coverage 4/4
    [reverted] 2/4 affected, confirmed escapes 2
      tasks: candidate-run, legacy
      human asks 0 on 0/2 tasks
      weighted tokens median unavailable (0/2 tasks)
      no intervention recorded
    [missed-caller] 2/4 affected, confirmed escapes 1
      tasks: base-run, legacy
      human asks 1 on 1/2 tasks
      weighted tokens median 2.6M (1/2 tasks)
      intervention compare: baseline {BASELINE} 1/2 affected, candidate {CANDIDATE} 0/1 affected
      intervention second-fix: baseline {BASELINE} 1/2 affected, candidate {CANDIDATE}f no data
    [frequent] 3/4 affected, confirmed escapes 0
      tasks: base-clean, candidate-run, legacy
      human asks 1 on 1/3 tasks
      weighted tokens median unavailable (0/3 tasks)
      no intervention recorded
    [early] 2/4 affected, confirmed escapes 0
      tasks: base-clean, legacy
      human asks 1 on 1/2 tasks
      weighted tokens median unavailable (0/2 tasks)
      no intervention recorded
""")

    def test_no_opportunity_when_same_class_is_on_one_merge_per_repo(self):
        self.create("one", 31)
        self.create("two", 32, repo="gadgets")
        self.append(("one", 1, "say", {"text": "lesson: [unique] one task"}),
                    ("one", 1, "say", {"text": "lesson: [unique] same task again"}),
                    ("two", 1, "say", {"text": "lesson: [unique] in another repo"}))
        done = self.run_report()
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertNotIn("improvement opportunities:", done.stdout)


class Proposals(unittest.TestCase):
    run_report, append, log = Report.run_report, Report.append, Report.log
    fields = {
        "rsi": "missed-caller", "rsi_method": "regression-test", "rsi_evidence": "task-12, task-17",
        "rsi_hypothesis": "Replay both misses to expose incomplete scans", "rsi_change": "Check every caller",
        "rsi_baseline": "same frozen inputs", "rsi_test": "fewer misses", "rsi_guard": "unchanged human asks",
        "rsi_rollback": "revert the change",
    }
    evaluation = {"rsi_eval": "eval/replay-a.json"}
    decision = {"rsi_decision": "decision 37"}
    observation = {"intervention": f"missed-caller:{BASELINE}:{CANDIDATE}"}
    result = {"rsi_result": "outcome sample in report 14"}

    def setUp(self):
        Report.setUp(self)
        (self.led / "events.jsonl").write_text("")

    def record(self, task, fields, kind=None):
        initial = {"kind": "request", "text": "test request", "from": "human"} if kind == "request" else {}
        self.append((task, 42, "new", {"title": task, "fields": initial}),
                    (task, 41, "set", {"fields": fields}))

    def test_records_and_counts_current_stage_whatever_the_window(self):
        self.record("earliest", self.fields)
        self.record("rejected", {**self.fields, **self.decision, "rsi_stage": "rejected"})
        self.record("evaluated", {**self.fields, **self.evaluation, "rsi_stage": "evaluated"})
        self.record("approved", {**self.fields, **self.evaluation, **self.decision, "rsi_stage": "approved"})
        self.record("other-method", {**self.fields, "rsi_method": "prompt-edit"})
        observed = {**self.fields, **self.evaluation, **self.decision, **self.observation}
        self.record("observing", {**observed, "rsi_stage": "observing"})
        for stage in ("effective", "ineffective", "inconclusive", "retained", "retired"):
            self.record(stage, {**observed, **self.result, "rsi_stage": stage})
        done = self.run_report("--since", "1")
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertIn("rsi proposals:\n", done.stdout)
        self.assertIn("  earliest [missed-caller] method=regression-test stage=proposed\n", done.stdout)
        self.assertIn("  retained [missed-caller] method=regression-test stage=retained\n", done.stdout)
        self.assertIn("rsi_eval=eval/replay-a.json", done.stdout)
        self.assertIn("rsi_decision=decision 37", done.stdout)
        self.assertIn("rsi_result=outcome sample in report 14", done.stdout)
        self.assertIn("  prompt-edit: 1 proposal, effective 0/1, ineffective 0/1, inconclusive 0/1, "
                      "pending 1/1, retired 0/1, rejected 0/1\n", done.stdout)
        self.assertIn("  regression-test: 10 proposals, effective 2/10, ineffective 1/10, inconclusive 1/10, "
                      "pending 4/10, retired 1/10, rejected 1/10\n", done.stdout)
        self.assertIn("    stages: proposed 1, evaluated 1, approved 1, observing 1, effective 1, "
                      "ineffective 1, inconclusive 1, retained 1, retired 1, rejected 1\n", done.stdout)

    def test_malformed_records_are_reported_and_do_not_enter_method_totals(self):
        stage_fields = {**self.fields, **self.evaluation, **self.decision}
        self.record("valid", self.fields)
        self.record("orphaned", {"rsi_method": "typo"})
        self.record("bad-class", {**self.fields, "rsi": "clean"})
        self.record("bad-method", {**self.fields, "rsi_method": "A method"})
        self.record("bad-stage", {**self.fields, "rsi_stage": "success"})
        self.record("no-eval", {**self.fields, "rsi_stage": "evaluated"})
        self.record("no-approval", {**self.fields, **self.evaluation, "rsi_stage": "approved"})
        self.record("no-rejection", {**self.fields, "rsi_stage": "rejected"})
        self.record("no-comparison", {**stage_fields, "rsi_stage": "observing"})
        self.record("different-class", {**stage_fields, "rsi_stage": "observing",
                                        "intervention": f"stale-base:{BASELINE}:{CANDIDATE}"})
        self.record("invalid-comparison", {**stage_fields, "rsi_stage": "observing",
                                            "intervention": f"missed-caller:{BASELINE}:{BASELINE}"})
        self.record("no-result", {**stage_fields, **self.observation, "rsi_stage": "effective"})
        self.record("on-request", self.fields, kind="request")
        done = self.run_report()
        self.assertEqual(done.returncode, 1, done.stderr)
        for task, cause in (
            ("orphaned", "missing rsi,"), ("bad-class", "invalid rsi"), ("bad-method", "invalid rsi_method"),
            ("bad-stage", "invalid rsi_stage"), ("no-eval", "missing rsi_eval"), ("no-approval", "missing rsi_decision"),
            ("no-rejection", "missing rsi_decision"), ("no-comparison", "requires a valid intervention"),
            ("different-class", "requires a valid intervention"), ("invalid-comparison", "requires a valid intervention"),
            ("no-result", "missing rsi_result"),
        ):
            self.assertIn(f"RSI proposal on {task}: {cause}", done.stderr)
        self.assertNotIn("  on-request [missed-caller]", done.stdout)
        self.assertIn("  regression-test: 1 proposal, effective 0/1, ineffective 0/1, inconclusive 0/1, "
                      "pending 1/1, retired 0/1, rejected 0/1\n", done.stdout)

    def test_proposal_fields_are_escaped_and_reporting_is_read_only(self):
        escaped = {field: ESC for field in self.fields if field not in ("rsi", "rsi_method")}
        self.record("control-characters", {**self.fields, **escaped, "rsi_stage": "retained",
                                            "rsi_eval": ESC, "rsi_decision": ESC, "rsi_result": ESC, **self.observation})
        (self.home / "Library").mkdir()
        before = snapshot((self.state, None), (self.home, "Library"))
        done = self.run_report()
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertEqual(snapshot((self.state, None), (self.home, "Library")), before)
        for field in (*escaped, "rsi_eval", "rsi_decision", "rsi_result"):
            self.assertIn(f'{field}="x\\n\\u001b[2J\\u061c"', done.stdout)
        self.assertEqual([c for c in done.stdout if not c.isprintable() and c != "\n"], [])


def git(where, *args, date=None, data=b""):
    """git's output in where, with no config of the user's, and date, given, as the author's and the committer's."""
    env = {"PATH": os.environ["PATH"], "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
           "GIT_OPTIONAL_LOCKS": "0", "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@x", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@x", **({"GIT_AUTHOR_DATE": date, "GIT_COMMITTER_DATE": date} if date else {})}
    return subprocess.run(["git", "-C", str(where), "-c", "commit.gpgsign=false", *args], input=data, env=env,
                          capture_output=True, check=True).stdout.decode().strip()


# (name, parents, date, message) of each commit of acme/widgets, oldest first; a message names an earlier commit's sha
# as {name}. Each row of Outcomes has its own commits: an own commit by squash subject (alpha) or by its merge (bravo),
# a revert (bravo's back) and one on a second parent that also names the PR (delta's undo), a mention (charlie's again),
# and one mention refused by each rule: another repo's #15 (port), #160 (bump), a merge of a branch (sync), the own
# commit of the task that repairs #18 (india), and a commit dated before the merge of #20 (plan).
COMMITS = [
    ("start", (), "2025-11-01T00:00:00Z", "Start (#11)"),  # before every task was created: not read, though it names #11
    ("plan", ("start",), "2026-01-01T08:00:00Z", "Plan juliet, #20"),
    ("delta", ("plan",), "2026-01-01T08:30:00Z", "Cap the pool (#14)"),
    ("alpha", ("delta",), "2026-01-01T09:00:00Z", "Add the retry (#11)"),
    ("charlie", ("alpha",), "2026-01-01T10:00:00Z", "Cap the queue (#13)"),
    *[(t, (p,), f"2026-01-01T{h}:00:00Z", f"Ship {t} (#{n})") for t, p, h, n in (
        ("echo", "charlie", 12, 15), ("foxtrot", "echo", 13, 16), ("golf", "foxtrot", 14, 17),
        ("hotel", "golf", 15, 18), ("kilo", "hotel", 16, 22), ("lima", "kilo", 17, 23), ("november", "lima", 18, 24))],
    ("cap", ("november",), "2026-01-02T08:00:00Z", "Ship the cap"),
    ("bravo", ("november", "cap"), "2026-01-02T09:00:00Z", "Merge pull request #12 from acme/bravo\n\nShip the cap"),
    ("juliet", ("bravo",), "2026-01-02T10:00:00Z", "Ship juliet (#20)"),
    ("docs", ("juliet",), "2026-01-02T11:00:00Z", "Docs for #22"),
    ("undo", ("docs",), "2026-01-03T10:00:00Z", 'Revert "Cap the pool (#14)"\n\nThis reverts commit {delta}.'),
    ("undone", ("docs", "undo"), "2026-01-03T11:00:00Z", "Merge pull request #30 from acme/undo\n\nUndo the pool cap"),
    ("port", ("undone",), "2026-01-03T12:00:00Z", "Port other/widgets#15"),
    ("bump", ("port",), "2026-01-03T13:00:00Z", "Bump #160"),
    ("tidy", ("bump",), "2026-01-03T14:00:00Z", "Tidy"),
    ("sync", ("bump", "tidy"), "2026-01-03T15:00:00Z", "Merge branch 'side', after #17"),
    ("india", ("sync",), "2026-01-03T16:00:00Z", "Fix the hotel cap, #18 (#19)"),  # the clone's main stops here
    ("back", ("india",), "2026-01-04T09:00:00Z", "Back out the ship\n\nThis reverts commit {bravo}."),
    ("again", ("back",), "2026-01-04T10:00:00Z", "Retry the cap, after #12/#13"),
    ("escape", ("again",), "2026-01-04T11:00:00Z", "Retry x\n\x1b[2J؜ (#41)\n\nFollows #13."),
    ("retry", ("escape",), "2026-01-05T12:00:00Z", "Retry after #11"),
]
DONE = {"alpha": 11, "bravo": 12, "charlie": 13, "delta": 14, "echo": 15, "foxtrot": 16, "golf": 17, "hotel": 18,
        "india": 19, "juliet": 20, "kilo": 22, "lima": 23, "november": 24, "papa": 25}  # papa's #25 is not on main


class Outcomes(unittest.TestCase):
    """The outcomes: sections, on a scratch clone of acme/widgets whose origin/main is ahead of its main."""
    run_report, append, log = Report.run_report, Report.append, Report.log

    def setUp(self):
        Report.setUp(self)  # its scratch ledger, `ledger` and environment; the events are replaced below
        self.up, self.clone, self.sha = self.tmp / "up", self.tmp / "clone", {}
        git(self.tmp, "init", "-q", "-b", "main", str(self.up))
        tree = git(self.up, "mktree")
        for name, parents, date, message in COMMITS:
            self.sha[name] = git(self.up, "commit-tree", tree, *[a for p in parents for a in ("-p", self.sha[p])],
                                 date=date, data=message.format(**self.sha).encode())
            if name == "india":
                git(self.up, "update-ref", "refs/heads/main", self.sha[name])
                git(self.tmp, "clone", "-q", str(self.up), str(self.clone))
        git(self.up, "update-ref", "refs/heads/main", self.sha["retry"])
        git(self.clone, "fetch", "-q", "origin")
        git(self.clone, "remote", "set-url", "origin", "https://github.com/acme/widgets.git")
        (self.clone / "notes.txt").write_text("untracked\n")
        s, made, ended = self.sha, "2025-12-01T00:00:00Z", "2026-01-10T00:00:00Z"
        events = [(t, "2026-01-06T00:00:00Z" if t == "papa" else made, "new", {"title": t.title()})
                  for t in (*DONE, "mike", "oscar")]  # papa, created last, does not bound the scan
        events += [(t, ended, "set", {"fields": {"pr": pr(n), "repo": str(self.clone), "state": "done"}})
                   for t, n in DONE.items()]
        events += [("india", ended, "set", {"fields": {"repairs": pr(18)}}),
                   ("mike", ended, "set", {"fields": {"repairs": pr(23)}})]
        events += [(t, ended, "say", {"text": f"outcome: {text}"}) for t, text in (
            ("alpha", f"[stale-base] {s['retry']} rebased onto a stale base"),
            ("charlie", f"[clean] {s['again'][:-1]}{'0' if s['again'][-1] != '0' else '1'} one character off"),
            ("hotel", "[handoff] india the brief left the cap out"),
            ("kilo", f"[clean] {s['docs']} docs only"),
            ("oscar", f"[unowned-rule] {pr(24)} a rule nobody owned"),
            ("oscar", f"[unowned-rule] {pr(9)}#discussion_r1 merged before this ledger began"),
            ("oscar", "[unowned-rule] https://github.com/acme/gadgets/pull/7 another repo"),
            ("oscar", f"[clean] {pr(8)} no defect"))]
        lines(self.led / "events.jsonl", [{"v": 3, "seq": seq, "actor": "driver", "task": task, "kind": kind, "at": at,
                                           **fields} for seq, (task, at, kind, fields) in enumerate(events, 1)])

    def section(self, out):
        return out[out.index("\noutcomes: ") + 1:]

    def test_the_outcomes_of_every_merged_pr_whatever_the_window(self):
        s = self.sha
        done = self.run_report("--since", "1")
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertIn("\nmerged: 0 tasks\n", done.stdout)
        self.assertEqual(self.section(done.stdout), f"""\
outcomes: acme/gadgets, every merged PR on this ledger, not scanned: no clone known
  1 merged: 1 escaped, 0 not scanned
  by class: [unowned-rule] 1
  - https://github.com/acme/gadgets/pull/7 escaped: [unowned-rule] noted on oscar
outcomes: acme/widgets, every merged PR on this ledger, from origin/main of {self.clone} at 2026-01-05
  15 merged: 5 escaped, 3 to judge, 6 none found, 1 not on main
  by class: [handoff] 1, [stale-base] 1, [unowned-rule] 2
  alpha {pr(11)} escaped: [stale-base] {s['retry']}, 4 days after its merge
  hotel {pr(18)} escaped: [handoff] repaired by india
  lima {pr(23)} escaped: repaired by mike
  november {pr(24)} escaped: [unowned-rule] noted on oscar
  - {pr(9)} escaped: [unowned-rule] noted on oscar
  bravo {pr(12)} to judge: {s['back']} reverts it, 2 days after its merge: Back out the ship
  bravo {pr(12)} to judge: {s['again']} names #12, 2 days after its merge: Retry the cap, after #12/#13
  charlie {pr(13)} to judge: {s['again']} names #13, 3 days after its merge: Retry the cap, after #12/#13
  charlie {pr(13)} to judge: {s['escape']} names #13, 3 days after its merge: "Retry x \\u001b[2J\\u061c (#41)"
  delta {pr(14)} to judge: {s['undo']} reverts it, 2 days after its merge: Revert "Cap the pool (#14)"
  papa {pr(25)} not on main
""")

    def test_the_branch_scanned_is_origin_main_ahead_of_main(self):
        self.assertEqual(git(self.clone, "rev-parse", "main"), self.sha["india"])
        out = self.run_report().stdout
        self.assertIn(f"\n  charlie {pr(13)} to judge: {self.sha['again']} names #13, 3 days after its merge", out)

    def test_a_subject_from_outside_prints_escaped_on_one_line(self):
        out = self.run_report().stdout
        self.assertIn(f'\n  charlie {pr(13)} to judge: {self.sha["escape"]} names #13, 3 days after its merge: '
                      '"Retry x \\u001b[2J\\u061c (#41)"\n', out)
        self.assertEqual([c for c in out if not c.isprintable() and c != "\n"], [])

    def test_the_scan_changes_nothing_in_the_clone(self):
        state = lambda: (snapshot((self.clone, None)), git(self.clone, "status", "--porcelain"),
                         git(self.clone, "for-each-ref"))
        before = state()
        self.assertEqual(self.run_report().returncode, 0)
        self.assertEqual(state(), before)
        self.assertEqual(before[1], "?? notes.txt")

    def test_a_git_dir_of_the_caller_changes_no_line(self):
        first, other = self.run_report(), self.run_report(GIT_DIR=str(self.up / ".git"))
        self.assertIn("from origin/main of", first.stdout)
        self.assertEqual((other.returncode, other.stdout, other.stderr), (first.returncode, first.stdout, first.stderr))

    def not_scanned(self, code, reason, counts="15 merged: 5 escaped, 10 not scanned"):
        done = self.run_report()
        self.assertEqual(done.returncode, code, done.stderr)
        self.assertIn(f"\noutcomes: acme/widgets, every merged PR on this ledger, not scanned: {reason}\n  {counts}\n",
                      done.stdout)
        self.assertIn(f"\n  alpha {pr(11)} escaped: [stale-base] {self.sha['retry']}\n  hotel {pr(18)} escaped: "
                      "[handoff] repaired by india\n", done.stdout)  # the escapes the ledger knows, with no days
        return done.stderr

    def test_a_gone_clone_is_not_scanned_and_lists_its_escapes(self):
        self.clone.rename(self.tmp / "moved")
        self.assertEqual(self.not_scanned(0, f"no clone at {self.clone}"), "")

    def test_an_origin_naming_another_repo_is_not_scanned_and_lists_its_escapes(self):
        git(self.clone, "remote", "set-url", "origin", "git@github.com-work:acme/other.git")  # an ssh host alias
        self.assertEqual(self.not_scanned(0, f"origin of {self.clone} is acme/other"), "")

    def test_a_clone_git_cannot_read_exits_1_with_its_error(self):
        for f in (self.clone / ".git/objects").rglob("*"):
            if f.is_file() and f.parent.name != "info":
                f.unlink()
        err = self.not_scanned(1, f"git failed on {self.clone}")
        self.assertTrue(err.startswith("cos report: git log ") and f" in {self.clone} failed: fatal: " in err, err)
        self.assertEqual(err.count("\n"), 1, err)

    def test_an_unreadable_folder_named_first_is_named_and_the_next_clone_scanned(self):
        stale = self.tmp / "a-stale"
        stale.mkdir()
        self.append(("papa", 0, "set", {"fields": {"repo": str(stale)}}))
        done = self.run_report()
        self.assertEqual(done.returncode, 1)
        self.assertIn(f"\noutcomes: acme/widgets, every merged PR on this ledger, from origin/main of {self.clone} at ", done.stdout)
        self.assertTrue(done.stderr.startswith(f"cos report: git remote in {stale} failed: fatal: "), done.stderr)

    def test_a_clone_with_no_default_branch_exits_1(self):
        git(self.clone, "remote", "set-head", "origin", "-d")
        git(self.clone, "update-ref", "-d", "refs/remotes/origin/main")
        git(self.clone, "branch", "-m", "main", "trunk")
        self.assertEqual(self.not_scanned(1, f"no default branch in {self.clone}"), f"cos report: {self.clone}: no "
                         "default branch (origin/HEAD, origin/main, origin/master, main, master)\n")

    def test_outcome_classes_on_two_tasks_join_the_class_listing_and_clean_never(self):
        self.append(*[(t, 1, "say", {"text": f"outcome: [{c}] {t}-{c} x"}) for t in ("alpha", "bravo")
                      for c in ("stale-base", "clean")])
        out = self.run_report().stdout
        self.assertIn("\nlessons: 0 recorded, 0 with no class\n  [stale-base] on 2 tasks: alpha, bravo\n"
                      "    alpha: [stale-base] alpha-stale-base x\n    bravo: [stale-base] bravo-stale-base x\n"
                      "findings by origin: ", out)

    def test_comparison_uses_judged_outcomes_and_keeps_incomplete_coverage_visible(self):
        baseline = ("alpha", "bravo", "kilo")
        candidate = ("hotel", "lima", "papa")
        log = self.led / "events.jsonl"
        events = [json.loads(line) for line in log.read_text().splitlines()]
        with_launches = []
        for event in events:
            if event.get("fields", {}).get("state") == "done" and event["task"] in (*baseline, *candidate):
                build = BASELINE if event["task"] in baseline else CANDIDATE
                with_launches.append({**event, "fields": {"cos_build": build, "terms_digest": BASE_TERMS}})
            with_launches.append(event)
        lines(log, [{**event, "seq": seq} for seq, event in enumerate(with_launches, 1)])
        Comparisons.declare(self, f"stale-base:{BASELINE}:{CANDIDATE}")
        done = self.run_report("--since", "99999")
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        # Alpha's escape and kilo's judged clean commit are covered. Bravo has undecided candidates.
        self.assertIn(f"    baseline {BASELINE}: 3 merged: alpha, bravo, kilo\n"
                      "      [stale-base] lessons 0/3, confirmed escapes 1/3, all known escapes 1/3, "
                      "incomplete outcome coverage 1/3\n", done.stdout)
        # Hotel's classified repair is covered. Lima's unclassified repair and papa's off-branch PR are incomplete.
        self.assertIn(f"    candidate {CANDIDATE}: 3 merged: hotel, lima, papa\n"
                      "      [stale-base] lessons 0/3, confirmed escapes 0/3, all known escapes 2/3, "
                      "incomplete outcome coverage 2/3\n", done.stdout)


if __name__ == "__main__":
    unittest.main()
