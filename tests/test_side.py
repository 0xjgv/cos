import fcntl
import json
import os
import pty
import re
import signal
import struct
import subprocess
import sys
import tempfile
import termios
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "cos/bin"))

import leadpane  # noqa: E402
import side  # noqa: E402

AGENT_VARS = ("LEDGER_AS", "CLAUDECODE", "CODEX_THREAD_ID", "ANTIGRAVITY_CONVERSATION_ID", "COS_ROLE")
# A fake Rex: one session, one tab, its panes in state.json; each call is logged there.
FAKE_REX = """#!{python}
import json, sys
path = {state!r}
st = json.load(open(path))
args = [a for a in sys.argv[1:] if a != "--autostart=false"]
if args[:1] == ["--timeout"]:
    args = args[2:]
st["log"].append(args)
blocks = st["blocks"]
def opt(name):
    return args[args.index(name) + 1] if name in args else None
def missing(target):
    print('Error: block target "%s" not found' % target, file=sys.stderr)
    sys.exit(1)
out = None
if args[:2] == ["session", "inspect"]:
    if args[2] not in blocks and args[2] != "session:s":
        json.dump(st, open(path, "w"))
        missing(args[2])
    out = {{"session_id": "session:s", "windows": [{{"window_id": "window:w", "layers": [{{"blocks": [
        {{"block_id": b, "label": v["label"]}} for b, v in blocks.items()]}}]}}]}}
elif args[:2] == ["block", "call"]:
    b = blocks.get(opt("-b")) or missing(opt("-b"))
    out = {{"foreground": {{"name": b["fg"]}}}} if args[-1] == "process" else {{"records": []}}
elif args[:2] == ["block", "close"]:
    blocks.pop(args[-1], None) if args[-1] in blocks else missing(args[-1])
elif args[:1] == ["split"]:
    new = "block:side%d" % len(st["log"])
    blocks[new] = {{"label": opt("--label"), "fg": "python3.9"}}
    out = {{"block_ids": [new]}}
json.dump(st, open(path, "w"))
if out is not None:
    print(json.dumps(out))
"""


def stub(folder, name, body):
    path = Path(folder) / name
    path.write_text(body)
    path.chmod(0o755)


def pr_url(n):
    return f"https://github.com/o/r/pull/{n}"


def pr_last(n, title, sha="a" * 40, state="OPEN", ready=False, flags=(), checks="SUCCESS"):
    """A PR object's last read (PR.last) as the poller stores it."""
    return {"url": pr_url(n), "number": n, "title": title, "sha": sha, "state": state, "ready": ready,
            "flags": list(flags), "checks": {"rollup": checks}, "review": "NONE", "read_at": "2026-12-02T00:00:00Z"}


def merge_fixture():
    """A board and Restate read: #11 ready, #12 failing, #9 waiting on #12's task, #10 after it, #13 ready but sent
    back at its head, #14 not read yet, #15 merged."""
    task = lambda tid, n, state="active", **f: {"id": tid, "title": f"task {tid}", "state": state,
                                                "fields": dict(pr=pr_url(n), **f)}
    tasks = [task("e", 9, state="blocked", wait_for="b"), task("a", 10, after="b"), task("c", 11), task("b", 12),
             task("d", 13, held="d" * 7), task("g", 14), task("f", 15), {"id": "x", "state": "active", "fields": {}}]
    reads = [pr_last(9, "wait for b"), pr_last(10, "after b", ready=True),
             pr_last(11, "ship the side pane merge order", ready=True), pr_last(12, "fix ci", flags=["ci-failed"],
                                                                                  checks="FAILURE"),
             pr_last(13, "sent back", sha="d" * 40, ready=True), pr_last(15, "done", state="MERGED")]
    return {"tasks": tasks, "requests": []}, {("PR", r["url"]): {"last": r} for r in reads}


class Open(unittest.TestCase):
    """cos chief's side pane: opened beside the chief's pane once, reused while it runs, replaced when it is a husk."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.state = self.tmp / "rex.json"
        self.rex({"block:chief": {"label": "chief", "fg": "claude"}})
        stub(self.tmp, "rex", FAKE_REX.format(python=sys.executable, state=str(self.state)))
        path = os.environ["PATH"]
        os.environ["PATH"] = f"{self.tmp}:{path}"
        self.addCleanup(os.environ.__setitem__, "PATH", path)
        self.ledger = str(self.tmp / "state/cos-x")

    def rex(self, blocks):
        self.state.write_text(json.dumps({"blocks": blocks, "log": []}))

    def calls(self, verb):
        return [a for a in json.loads(self.state.read_text())["log"] if a[:len(verb)] == verb]

    def test_it_opens_a_third_of_the_chiefs_tab_beside_it_unfocused_and_reuses_it(self):
        block, how = side.open_pane(self.ledger, "block:chief")
        self.assertEqual(how, "opened")
        split, = self.calls(["split"])
        command = split[split.index("--") + 1:]
        self.assertEqual(split[:split.index("--")],
                         ["split", "-s", "session:s", "-b", "block:chief", "--split=right", "--ratio", "33",
                          "--label", "cos-side:cos-x", "--focus=false", "--json"])
        self.assertEqual(command[0], "env")
        for key in AGENT_VARS:
            self.assertIn(key, command[command.index("-u", command.index(key) - 1) + 1:command.index("cos")])
        self.assertEqual(command[-3:], ["cos", "side", self.ledger])
        # A resume, a second launch: the live pane stays, and no second one opens.
        self.assertEqual(side.open_pane(self.ledger, "block:chief"), (block, "reused"))
        self.assertEqual(len(self.calls(["split"])), 1)
        self.assertEqual(self.calls(["block", "close"]), [])

    def test_a_husk_with_its_label_is_closed_and_replaced(self):
        self.rex({"block:chief": {"label": "chief", "fg": "claude"},
                  "block:husk": {"label": "cos-side:cos-x", "fg": "zsh"},
                  "block:other": {"label": "cos-side:cos-y", "fg": "python3.9"}})
        block, how = side.open_pane(self.ledger, "block:chief")
        self.assertEqual(how, "replaced")
        self.assertEqual(self.calls(["block", "close"]), [["block", "close", "-s", "session:s", "block:husk"]])
        self.assertEqual(len(self.calls(["split"])), 1)
        self.assertNotIn("block:husk", json.loads(self.state.read_text())["blocks"])
        self.assertIn("block:other", json.loads(self.state.read_text())["blocks"])

    def test_a_chief_pane_rex_does_not_know_is_an_error(self):
        with self.assertRaises(leadpane.Error):
            side.open_pane(self.ledger, "block:gone")
        self.assertEqual(self.calls(["split"]), [])

    def test_restart_stale_and_the_doorbell_never_select_it(self):
        # restart-stale types only into rex-agents workers, which rex-agents finds by this label prefix, and tells chiefs
        # over Reason with no pane; the doorbell types only into the pane `cos chief` exec'd in (tests/test_chief.py
        # checks its block is the chief's, not the side pane's).
        self.assertFalse(side.label(self.ledger).startswith(leadpane.WORKER))

# The key line under one ask with two options, and under two items.
KEYS = "Enter ★ · 1-2 pick · r reject · n note · s skip · ? keys"
KEYS_MOVE = "Enter ★ · 1-2 pick · r reject · n note · s skip · j/k move · ? keys"
PR = "https://github.com/o/r/pull/"
LONG_ASK = ("How should cos CI run on pull requests, given that every run costs about five hundred minutes a day and "
            "GitHub Free gives sixty-five? Pick one of the options below")
LONG_OPTION = "A: CI on demand plus a nightly run on main, about ten to twenty minutes a day"


class Render(unittest.TestCase):
    def item(self, n, kind="ask", ledger="cos-x", **more):
        return dict({"id": f"{ledger}:{kind}:#{n}", "ledger": ledger, "kind": kind, "task": None, "age": "5m",
                     "age_s": 300, "pr": "", "ask": f"question {n}", "text": f"question {n}\nin full", "sha": "", "diff": None,
                     "status": None, "options": ["yes: do it", "no"] if kind == "ask" else [], "rank": n, "n": n},
                    **more)

    def render(self, mine, sel=0, others=None, asked=("no open requests",), keys=False, problems=(), note="",
               size=(100, 40)):
        return side.render(mine, sel, others or {}, list(asked), keys, list(problems), note, size)

    def test_a_claude_code_chiefs_pane_shows_the_to_do_and_one_line_counting_what_waits(self):
        mine = [self.item(1), self.item(2, kind="ready"), self.item(3, kind="prompt")]
        asked = ["driver:", "  req-1 ship it", "  req-2 fix the side pane"]
        lines = side.todo_layout(mine + [self.item(4, kind="ready", held=True),
                                         self.item(5, kind="ready", merging="waits on CI")],
                                 asked, ["restate unreachable"], "", (100, 12))
        self.assertEqual(lines, ["TO-DO  driver 2", "driver:", "  req-1 ship it", "  req-2 fix the side pane",
                                 "─" * 100,
                                 "2 here: answered in the chief, or `cos queue --next` · 3 more in `cos queue`",
                                 "restate unreachable", "q quit"])
        self.assertEqual(side.todo_layout([], ["no open requests"], [], "", (80, 12))[-2:], ["No decision waits", "q quit"])
        # Never more rows than the pane has: the to-do gives way.
        short = side.todo_layout(mine, ["driver:"] + [f"  req-{n} work" for n in range(20)], [], "", (80, 8))
        self.assertLessEqual(len(short), 7)
        self.assertEqual((short[0], short[-1]), ("TO-DO  driver 20", "q quit"))

    def test_the_merge_order_lists_ready_prs_first_then_each_after_the_task_it_waits_on(self):
        found, objects = merge_fixture()
        got = [(r["number"], r["status"]) for r in side.merge_order(found, objects)]
        self.assertEqual(got, [(11, "ready"), (12, "failing"), (9, "waiting on b"), (10, "after b"), (13, "held"),
                               (14, "not read")])
        self.assertEqual(side.merge_order(None, objects), [])
        self.assertEqual([r["number"] for r in side.merge_order(found, None)], [11, 12, 9, 10, 13, 14, 15])

    def test_the_merge_order_follows_waits_through_a_task_with_no_pr_and_skips_bad_data(self):
        task = lambda tid, **f: {"id": tid, "title": tid, "state": "active", "fields": f}
        tasks = [task("c", pr=pr_url(10)), task("b", after="c"), task("a", pr=pr_url(5), after="b"),
                 # wait_for counts only while its task is blocked on it.
                 task("d", pr=pr_url(3), wait_for="c"),
                 # Never a link to anything but a PR's URL, and never a crash on data the ledger CLI does not write.
                 task("x", pr=pr_url(7) + "\x07\x1b[2J\x1b]0;pwned\x07"), task("y", pr=8), {"title": "no id"},
                 task("z", pr=pr_url(9), held=7)]
        objects = {("PR", pr_url(n)): {"last": pr_last(n, f"pr {n}", ready=n == 3)} for n in (3, 5, 9, 10)}
        objects[("PR", pr_url(9))]["last"]["checks"] = None
        got = [(r["number"], r["url"], r["status"]) for r in side.merge_order({"tasks": tasks, "requests": []},
                                                                             objects)]
        self.assertEqual(got, [(3, pr_url(3), "ready"), (10, pr_url(10), "in review"), (5, pr_url(5), "after b")])

    def test_an_after_on_a_task_whose_pr_merged_ends_though_cos_has_not_closed_that_task_yet(self):
        task = lambda tid, **f: {"id": tid, "title": tid, "state": "review", "fields": f}
        found = {"tasks": [task("c", pr=pr_url(10)), task("a", pr=pr_url(5), after="c")], "requests": []}
        objects = {("PR", pr_url(10)): {"last": pr_last(10, "c", state="MERGED")},
                   ("PR", pr_url(5)): {"last": pr_last(5, "a", ready=True)}}
        self.assertEqual([(r["number"], r["status"]) for r in side.merge_order(found, objects)], [(5, "ready")])

    def test_a_pr_the_human_rejected_at_its_head_is_sent_back_not_ready(self):
        found, objects = merge_fixture()
        verdicts = lambda task, sha, pr: {"reject"} if (task, sha, pr) == ("c", "a" * 40, pr_url(11)) else {"approve"}
        got = [(r["number"], r["status"]) for r in side.merge_order(found, objects, verdicts)]
        # Approved at its head, #10 still waits on b; rejected at its head, #11 ranks with the PRs not ready.
        self.assertEqual(got, [(11, "sent back"), (12, "failing"), (9, "waiting on b"), (10, "after b"), (13, "held"),
                               (14, "not read")])

    def test_a_status_word_per_pr_from_its_last_read(self):
        for flags, checks, ready, want in (((), "PENDING", False, "checks running"), (["conflict", "ci-failed"],
                                           "FAILURE", False, "conflict"),
                                           (["changes-requested"], "SUCCESS", False, "changes requested"),
                                           ((), "SUCCESS", False, "in review"), ((), "SUCCESS", True, "ready")):
            found = {"tasks": [{"id": "t", "state": "active", "fields": {"pr": pr_url(1)}}], "requests": []}
            objects = {("PR", pr_url(1)): {"last": pr_last(1, "x", flags=flags, checks=checks, ready=ready)}}
            self.assertEqual(side.merge_order(found, objects)[0]["status"], want, flags)

    def test_the_merge_order_shows_between_the_to_do_and_needs_you_each_pr_linked_on_a_terminal_only(self):
        prs = side.merge_order(*merge_fixture())
        lines = side.render([self.item(1)], 0, {}, ["no open requests"], False, [], "", (80, 40), prs)
        at = lines.index("MERGE ORDER (6)")
        self.assertLess(at, next(n for n, line in enumerate(lines) if line.startswith("NEEDS YOU")))
        self.assertTrue(lines[at + 1].startswith(" 1 #11 ship the side pane merge order"))
        self.assertTrue(lines[at + 1].endswith("  ready"))
        self.assertEqual(len(lines[at + 1]), 80)
        self.assertEqual(lines[at + 5], "  … 2 more")
        self.assertFalse(any("\x1b" in line for line in lines))
        linked, _ = side.layout([self.item(1)], 0, {}, ["no open requests"], False, [], "", (80, 40), prs, links=True)
        self.assertIn(f"\x1b]8;;{pr_url(11)}\x1b\\#11\x1b]8;;\x1b\\", linked[at + 1])
        # The same rows, each PR number its link.
        self.assertEqual([re.sub(r"\x1b\]8;;[^\x1b]*\x1b\\", "", line) for line in linked], lines)
        # Under 60 columns: the number and its status only.
        narrow = side.render([self.item(1)], 0, {}, ["no open requests"], False, [], "", (40, 40), prs)
        self.assertEqual(narrow[narrow.index("MERGE ORDER (6)") + 1:][:2], ["1 #11 ready", "2 #12 failing"])

    def test_on_a_short_pane_the_merge_order_folds_and_the_options_and_selected_item_keep_their_rows(self):
        prs = side.merge_order(*merge_fixture())
        ask = self.item(1, options=["yes: do it", "no", "later"])
        for size in ((80, 24), (80, 16), (80, 12), (40, 20), (40, 10)):
            lines = side.render([ask], 0, {}, ["no open requests"], False, [], "", size, prs)
            self.assertLessEqual(len(lines), size[1] - 1, size)
            for want in ("yes: do it", "no", "later"):
                self.assertTrue(any(want in line for line in lines), (size, want))
            rows = [line for line in lines if line[:2].strip().isdigit() and "#" in line]
            self.assertLessEqual(len(rows), side.MERGE_ROWS, size)
            if 0 < len(rows) < 6:
                self.assertIn(f"  … {6 - len(rows)} more", lines, size)
        tall = side.render([ask], 0, {}, ["no open requests"], False, [], "", (80, 24), prs)
        self.assertIn("MERGE ORDER (6)", tall)
        self.assertIn("  … 2 more", tall)

    def test_a_claude_code_chiefs_pane_shows_the_merge_order_under_the_to_do(self):
        prs = side.merge_order(*merge_fixture())
        lines = side.todo_layout([], ["driver:", "  req-1 ship it"], [], "", (80, 20), prs)
        self.assertEqual(lines[:4], ["TO-DO  driver 1", "driver:", "  req-1 ship it", "─" * 80])
        self.assertEqual(lines[4], "MERGE ORDER (6)")
        self.assertEqual(lines[-2:], ["No decision waits", "q quit"])

    def queued(self):
        """Every ledger's queue items: this ledger's ask (5m), prompt and ask of unknown age, another ledger's ask
        (5h), ready PR (2d) and held one, and a cos watch PR (4h)."""
        return [self.item(1, age="5m", age_s=300), self.item(2, kind="prompt", age="3d", age_s=3 * 86400),
                self.item(85, ledger="cos-dx-go", age="5h", age_s=5 * 3600, ask="Deploy tonight? It is late"),
                self.item(718, kind="ready", ledger="cos-corgea", age="2d", age_s=2 * 86400,
                          ask="merge #718 Harness fixes (review APPROVED, checks SUCCESS)"),
                self.item(9, kind="ready", ledger="cos-corgea", held=True, age="9d", age_s=9 * 86400),
                self.item(214, kind="ready", ledger="watch", age="4h", age_s=4 * 3600,
                          ask="merge #214 add the cli (review NONE, checks SUCCESS)"),
                self.item(3, age="-", age_s=None)]

    def test_a_claude_code_chiefs_pane_lists_every_ledgers_decisions_oldest_first_and_marks_the_overdue(self):
        items = self.queued()
        waiting = side.decisions(items)
        # Decisions only (asks, ready PRs not held), every ledger's and cos watch's, oldest first, unknown age last.
        self.assertEqual([i["id"] for i in waiting], ["cos-corgea:ready:#718", "cos-dx-go:ask:#85", "watch:ready:#214",
                                                      "cos-x:ask:#1", "cos-x:ask:#3"])
        mine = [i for i in items if i["ledger"] == "cos-x"]
        lines = side.todo_layout(mine, ["no open requests"], [], "", (80, 20), (), False, waiting)
        self.assertEqual(lines, ["TO-DO  no open requests", "─" * 80,
                                 side.spread("WAITING ON YOU (5)", "! past 15m: 3", 80),
                                 "! 2d  cos-corgea  ⇡ merge #718 Harness fixes",
                                 "! 5h  cos-dx-go   ? Deploy tonight?",
                                 "! 4h  watch       ⇡ merge #214 add the cli",
                                 "  5m  cos-x       ? question 1",
                                 "   -  cos-x       ? question 3",
                                 "2 here: answered in the chief, or `cos queue --next` · 1 more in `cos queue`",
                                 "q quit"])
        # None here, some elsewhere.
        self.assertEqual(side.todo_layout([], ["no open requests"], [], "", (80, 20), (), False, waiting)[-2],
                         "None here: answered in their chiefs, or `cos queue --next`")
        # On a terminal an overdue row is bold red, the rest as drawn.
        styled = side.todo_layout(mine, ["no open requests"], [], "", (80, 20), (), True, waiting)
        self.assertEqual(styled[3], "\x1b[1;31m! 2d  cos-corgea  ⇡ merge #718 Harness fixes\x1b[0m")
        self.assertEqual([re.sub(r"\x1b\[[0-9;]*m", "", line) for line in styled], lines)
        self.assertEqual(styled[6], "  5m  cos-x       ? question 1")
        # The threshold is COS_ASK_AFTER_MIN minutes, 15 when unset or not a number.
        for value, marked in (("1", 4), ("x", 3), ("", 3)):
            with mock.patch.dict(os.environ, COS_ASK_AFTER_MIN=value):
                got = side.todo_layout(mine, ["no open requests"], [], "", (80, 20), (), False, waiting)
            self.assertEqual(sum(line.startswith("! ") for line in got), marked, value)
        # A short pane keeps the oldest, counts the rest, and never draws more rows than it has.
        for size in ((80, 8), (40, 8), (20, 6)):
            short = side.todo_layout(mine, ["driver:"] + [f"  req-{n} work" for n in range(20)], ["p1"], "", size, (),
                                     False, waiting)
            self.assertLessEqual(len(short), size[1] - 1, size)
            self.assertTrue(all(len(line) <= max(size[0], 20) for line in short), short)
            self.assertEqual(short[-1], "q quit")
        short = side.todo_layout(mine, ["no open requests"], [], "", (80, 10), (), False, waiting)
        at = short.index(side.spread("WAITING ON YOU (5)", "! past 15m: 3", 80))
        self.assertTrue(short[at + 1].startswith("! 2d  cos-corgea"), short)
        more = next(n for n, line in enumerate(short) if line.startswith("  … "))
        self.assertEqual(short[more], f"  … {5 - (more - at - 1)} more")
        self.assertLess(more - at - 1, 5)

    def test_a_pane_that_decides_lists_every_ledgers_decisions_too_in_the_rows_left(self):
        waiting, prs = side.decisions(self.queued()), side.merge_order(*merge_fixture())
        lines = side.render([self.item(1)], 0, {"cos-dx-go": 1}, ["no open requests"], False, [], "", (80, 40), prs,
                            waiting)
        at = lines.index(side.spread("WAITING ON YOU (5)", "! past 15m: 3", 80))
        # Read-only, between the merge order and the next row; what the keys act on keeps its rows.
        self.assertLess(lines.index("MERGE ORDER (6)"), at)
        self.assertLess(at, next(n for n, line in enumerate(lines) if line.startswith("Next:")))
        self.assertEqual(lines[at + 1:at + 3], ["! 2d  cos-corgea  ⇡ merge #718 Harness fixes",
                                                "! 5h  cos-dx-go   ? Deploy tonight?"])
        self.assertTrue(any(line.startswith("NEEDS YOU (1)") for line in lines))
        self.assertIn(" 1 ★ yes: do it (recommended)", lines)
        # Below 60 columns too, and on short panes the options still show and it never draws more rows than it has.
        self.assertIn(side.spread("WAITING ON YOU (5)", "! past 15m: 3", 40),
                      side.render([self.item(1)], 0, {}, ["r1"], False, [], "", (40, 40), (), waiting))
        ask = self.item(1, options=["yes: do it", "no", "later"])
        for size in ((80, 24), (80, 12), (40, 20), (40, 10)):
            lines = side.render([ask], 0, {}, ["no open requests"], False, [], "", size, prs, waiting)
            self.assertLessEqual(len(lines), size[1] - 1, size)
            for want in ("yes: do it", "no", "later"):
                self.assertTrue(any(want in line for line in lines), (size, want))

    def test_the_first_row_names_the_key_that_does_the_recommended_thing(self):
        for i, want in ((self.item(853), 'Next: Enter → approve "yes: do it" (#853)'),
                        (self.item(854, options=[]), "Next: a → approve #854, or r → reject with a reason"),
                        (self.item(1, kind="ready", task="g", pr=PR + "184"), "Next: a then y → merge #184"),
                        (self.item(1, kind="ready", task="g", pr=PR + "184", held=True),
                         "Next: nothing to press: #184 is held until its lead pushes again"),
                        (self.item(1, kind="ready", task="g", pr=PR + "184", merging="waits on CI"),
                         "Next: nothing to press: cos merges #184 when verified; r sends it back"),
                        (self.item(1, kind="prompt", task="p", session="session:s", block="block:b"),
                         "Next: answer it in its pane: rex block focus -s session:s -b block:b"),
                        (self.item(1, kind="stalled", task="s", pr=PR + "7"),
                         "Next: n → note to its lead, or s → later (#7 has no GitHub activity)")):
            self.assertEqual(self.render([i])[2], want)
            self.assertEqual(self.render([self.item(9), i], sel=1)[2], want)
        self.assertEqual(self.render([])[2], "Nothing needs you")

    def test_a_title_cut_to_the_width_leaves_the_whole_question_in_the_detail(self):
        long = "Should the deploy run tonight once every check on the release branch is green and the on-call has said yes"
        lines = self.render([self.item(1, ask=long, text=long)], size=(72, 40))
        detail = " ".join(lines[len(lines) - lines[::-1].index("─" * 72) + 1:])
        self.assertIn("on-call has said yes", detail)

    def test_it_lists_this_ledgers_items_counts_other_ledgers_and_shows_the_selected_one_in_full(self):
        ready = self.item(184, kind="ready", task="g", pr=PR + "184", sha="1" * 40,
                          ask="merge #184 Harness fixes (review APPROVED, checks SUCCESS)",
                          status={"status": "ok", "detail": "checks SUCCESS · review APPROVED"},
                          diff={"additions": 30, "deletions": 4, "files": 3})
        lines = self.render([self.item(1), ready], others={"cos-y": 3, "watch": 1}, asked=["no open requests"])
        self.assertEqual(lines[:3], ["TO-DO  no open requests", "─" * 100, 'Next: Enter → approve "yes: do it" (#1)'])
        self.assertTrue(lines[3].startswith("NEEDS YOU (2)") and lines[3].endswith("other ledgers: 4 (cos-y 3, watch 1)"),
                        lines[3])
        self.assertTrue(lines[4].startswith("▶ ? question 1") and lines[4].endswith("5m  -"), lines[4])
        self.assertTrue(lines[5].startswith("  ⇡ merge #184 Harness fixes") and lines[5].endswith("5m  g"), lines[5])
        self.assertEqual(lines[6], "─" * 100)
        self.assertEqual(lines[7:], ["question 1", "cos-x:ask:#1 · task - · PR -", "in full",
                                     " 1 ★ yes: do it (recommended)", " 2 no", KEYS_MOVE])
        self.assertTrue(all(len(line) <= 100 for line in lines))
        lines = self.render([self.item(1), ready], sel=1, size=(140, 40))
        self.assertIn(f"cos-x:ready:#184 · task g · PR {PR}184 · ok: checks SUCCESS · review APPROVED · +30 -4 in 3 files",
                      lines)

    def test_the_selected_row_is_marked_and_the_detail_below_is_its_item(self):
        lines = self.render([self.item(1), self.item(2, options=[])], sel=1)
        self.assertEqual([line[:14] for line in lines if line[2:4] == "? "], ["  ? question 1", "▶ ? question 2"])
        text = "\n".join(lines)
        self.assertIn("question 2\ncos-x:ask:#2 · task - · PR -\nin full", text)
        self.assertNotIn("question 1\nin full", text)
        self.assertNotIn("yes: do it", text)

    def test_a_prompts_detail_ends_with_where_to_answer_it(self):
        lines = self.render([self.item(1, kind="prompt", task="p", session="session:s", block="block:b",
                                       ask="prompt: Allow edit of x.py?", text="prompt: Allow edit of x.py?")])
        self.assertEqual(lines[-2], "answer it in its pane: rex block focus -s session:s -b block:b")

    def test_a_wrapped_option_hangs_under_its_own_text(self):
        words = "keep CI on every pull request and pay for the extra minutes each day"
        lines = self.render([self.item(1, options=[f"A: {words}", f"B: {words}"])], size=(60, 40))
        a = next(n for n, line in enumerate(lines) if line.startswith(" 1 ★ A: keep"))
        b = next(n for n, line in enumerate(lines) if line.startswith(" 2 B: keep"))
        self.assertGreater(b - a, 1)
        self.assertTrue(all(line.startswith("     ") and line[5] != " " for line in lines[a + 1:b]), lines[a:b])
        self.assertTrue(lines[b + 1].startswith("   ") and lines[b + 1][3] != " ", lines[b:b + 2])
        self.assertIn("(recommended)", " ".join(lines[a:b]))
        self.assertNotIn("(recommended)", " ".join(lines[b:]))

    def test_no_line_is_wider_than_the_pane_or_cut_inside_a_word(self):
        mine = [self.item(853, task="local-checks", ask=LONG_ASK, text=LONG_ASK,
                          options=[LONG_OPTION, "B: a self-hosted runner on this Mac, which loads it while you work"]),
                self.item(184, kind="ready", task="harness-fixes", sha="1" * 40, pr=PR + "184",
                          ask="merge #184 Harness fixes for the stuck automation alerts that wake nobody at all "
                              "(review APPROVED, checks SUCCESS)"),
                self.item(3, kind="prompt", task="p", session="session:s", block="block:b",
                          ask="prompt: Allow edit of the configuration file that holds the deploy keys?")]
        asked = side.requests({"requests": [{"id": "req-1", "status": "pending", "owner": ["chief"],
                                             "title": "Trim the CI matrix down to the jobs that caught a real bug in "
                                                      "the last quarter"}]})
        for sel, keys in [(sel, False) for sel in range(len(mine))] + [(0, True)]:
            # Every word the pane can show, uncut: a word cut short before its … is not among them.
            whole = {w for line in self.render(mine, sel=sel, asked=asked, keys=keys, size=(1000, 200))
                     for w in line.split()}
            for width in (72, 40):
                lines = self.render(mine, sel=sel, asked=asked, keys=keys, size=(width, 60))
                for line in lines:
                    self.assertLessEqual(len(line), width, line)
                    for cut in re.findall(r"(\S+)…", line):
                        self.assertIn(cut, whole, line)
                self.assertTrue(any("…" in line for line in lines), lines)

    def test_a_held_ready_pr_shows_held_in_place_of_its_task(self):
        held = self.item(185, kind="ready", task="stuck-alerts", pr=PR + "185", held=True,
                         ask="merge #185 Stuck automation alerts (review APPROVED, checks SUCCESS)")
        row, = [line for line in self.render([self.item(1), held]) if "⇡" in line]
        self.assertTrue(row.endswith("5m  ⏸ held"), row)
        self.assertNotIn("stuck-alerts", row)

    def test_the_to_do_is_first_and_always_open_and_t_does_nothing(self):
        asked = ["human:", "  req-1 waiting Pick a db", "chief:", "  req-2 pending Trim CI", "  req-3 pending Docs"]
        lines = self.render([self.item(1)], asked=asked)
        self.assertEqual(lines[:7], ["TO-DO  human 1 · chief 2", *asked, "─" * 100])
        self.assertTrue(lines[7].startswith("Next: "), lines[7])
        self.assertIn("question 1\ncos-x:ask:#1 · task - · PR -\nin full", "\n".join(lines))
        self.assertNotIn(" t ", " ".join(lines) + " ")
        for placeholder in ("no open requests", "ledger read failed: requests not shown"):
            self.assertEqual(self.render([self.item(1)], asked=[placeholder])[:2], [f"TO-DO  {placeholder}", "─" * 100])
        # Nothing waiting: the to-do still shows in full.
        self.assertEqual(self.render([], asked=asked)[:6], ["TO-DO  human 1 · chief 2", *asked])

    def test_the_to_do_takes_a_third_of_the_rows_at_most_and_the_selected_item_still_shows(self):
        asked = ["chief:"] + [f"  req-{n} pending Request {n}" for n in range(1, 21)]
        mine = [self.item(n) for n in range(1, 4)]
        lines = self.render(mine, sel=2, asked=asked, size=(80, 24))
        rule = lines.index("─" * 80)
        self.assertEqual(rule, 24 // 3)
        self.assertEqual(lines[:rule], ["TO-DO  chief 20", "chief:", *asked[1:6], "  … 15 more"])
        self.assertTrue(any(line.startswith("▶ ? question 3") for line in lines), lines)
        self.assertIn(" 1 ★ yes: do it (recommended)", lines)
        self.assertIn(" 2 no", lines)
        # An owner whose requests are all cut is not left alone above the … row.
        lines = self.render(mine, asked=["a:", "  r1", "  r2", "  r3", "b:", "  r4", "  r5"], size=(80, 12))
        self.assertEqual(lines[:lines.index("─" * 80)], ["TO-DO  a 3 · b 2", "  … 5 more"])
        lines = self.render(mine, asked=["a:", "  r1", "  r2", "b:", "  r4", "  r5"], size=(80, 18))
        self.assertEqual(lines[:lines.index("─" * 80)], ["TO-DO  a 2 · b 2", "a:", "  r1", "  r2", "  … 2 more"])
        # So short a pane that the selected row needs every row: the to-do gives them up.
        for rows in (5, 6, 8):
            self.assertTrue(any(line.startswith("▶ ? question 3")
                                for line in self.render(mine, sel=2, asked=asked, size=(80, rows))))

    def test_an_asks_options_always_show_or_enter_and_the_digits_are_refused(self):
        mine = [self.item(n, options=[f"{c}: option {c} for question {n}" for c in "ABCD"]) for n in range(1, 5)]
        for size, fits in (((80, 12), True), ((107, 9), False), ((40, 12), True), ((40, 7), False)):
            lines, hidden = side.layout(mine, 0, {}, ["no open requests"], False, [], "", size)
            self.assertEqual(lines, self.render(mine, size=size))
            self.assertEqual(hidden, not fits, (size, lines))
            if fits:
                self.assertTrue(any(line.startswith("Next: Enter") for line in lines), (size, lines))
                for o in mine[0]["options"]:
                    self.assertTrue(any(o in line for line in lines), (size, o, lines))
            else:
                self.assertIn(side.HIDDEN, lines)
                self.assertFalse([line for line in lines if line.startswith("Next:")], lines)
        # Hidden, the notice is in the rows the keys win, however short the pane, and the keys omit Enter and 1-9.
        for size in ((80, 6), (107, 9), (40, 6), (40, 7)):
            lines, hidden = side.layout(mine, 0, {}, ["no open requests"], False, [], "", size)
            self.assertTrue(hidden, size)
            keys = lines[lines.index(side.HIDDEN) + 1:]
            self.assertEqual(" · ".join(keys), "r reject · n note · s skip · j/k move · ? keys", size)
        # Under 60 columns the question shows with its options: never an option without what it answers.
        for size in ((20, 8), (30, 9), (40, 8), (40, 9)):
            lines, hidden = side.layout(mine[:2], 0, {}, ["no open requests"], False, [], "", size)
            self.assertTrue(hidden or "> question 1" in lines, (size, lines))
        # The question's body and the list give way first, then the to-do.
        lines = self.render(mine, asked=["chief:", "  req-1 pending Pick a db"], size=(80, 14))
        self.assertEqual(lines[:4], ["TO-DO  chief 1", "chief:", "  req-1 pending Pick a db", "─" * 80])
        self.assertNotIn("in full", lines)
        self.assertEqual([line[:3] for line in lines if line.startswith("▶") or line.startswith("  ?")], ["▶ ?"])

    def test_the_key_line_names_in_words_only_the_keys_the_selected_item_takes(self):
        ready = self.item(1, kind="ready", task="g", pr=PR + "184")
        for i, want in ((self.item(1), KEYS),
                        (self.item(1, options=["a", "b", "c"]), "Enter ★ · 1-3 pick · r reject · n note · s skip · ? keys"),
                        (self.item(1, options=[]), "a approve · r reject · n note · s skip · ? keys"),
                        (ready, "a merge · r send back · s skip · ? keys"),
                        (dict(ready, held=True), "r send back · s skip · ? keys"),
                        (dict(ready, merging="waits on CI"), "r send back · s skip · ? keys"),
                        (self.item(1, kind="prompt", task="p", session="session:s", block="block:b"),
                         "answer in its pane · s skip · ? keys"),
                        (self.item(1, kind="stalled", task="s", pr=PR + "7"), "n note · r reject · s skip · ? keys")):
            self.assertEqual(self.render([i])[-1], want)
        self.assertEqual(self.render([])[-1], "q quit · ? keys")
        self.assertEqual(self.render([self.item(1), self.item(2)])[-1], KEYS_MOVE)
        # Too narrow for two rows: the first row and ? keys, so the selected item keeps its rows.
        lines = self.render([self.item(1), self.item(2)], size=(20, 9))
        self.assertEqual(lines[-5:], ["> question 1", "1 ★ yes: do it", "2 no", "Enter ★ · 1-2 pick", "? keys"])
        # A narrow pane breaks it between keys, never inside one.
        self.assertEqual(self.render([self.item(1), self.item(2)], size=(40, 40))[-2:],
                         ["Enter ★ · 1-2 pick · r reject · n note", "s skip · j/k move · ? keys"])

    def test_question_mark_shows_every_key_in_place_of_the_detail(self):
        for size in ((100, 40), (40, 40)):
            lines = self.render([self.item(1)], keys=True, size=size)
            text = "\n".join(lines)
            self.assertNotIn("in full", text)
            self.assertNotIn("yes: do it (recommended)", text)
            for k in ("Enter", "1-9", "a", "r", "n", "/", "s", "j/k", "q"):
                self.assertTrue(any(line.startswith(f"{k} ") for line in lines), (k, lines))
            self.assertIn("KEYS  any key closes this", lines)
        # The table wins the rows the to-do and the list would take.
        asked = ["chief:"] + [f"  req-{n} pending Request {n}" for n in range(1, 21)]
        for size in ((80, 24), (40, 24)):
            lines = self.render([self.item(n) for n in range(1, 11)], keys=True, asked=asked, size=size)
            for k in ("Enter", "1-9", "a", "r", "n", "/", "s", "j/k", "q"):
                self.assertTrue(any(line.startswith(f"{k} ") for line in lines), (size, k, lines))

    def test_under_60_columns_it_shows_the_next_line_counts_and_the_selected_item_only(self):
        lines = self.render([self.item(1, ask="x" * 200), self.item(2)], others={"cos-y": 3}, asked=["r1"],
                            size=(40, 40))
        self.assertTrue(all(len(line) <= 40 for line in lines), lines)
        self.assertEqual(lines[:5], ["TO-DO  r1", 'Next: Enter → approve "yes: do it" (#1)', "needs you 2 · other 3",
                                     "> " + "x" * 37 + "…", "1 ★ yes: do it"])
        self.assertNotIn("question 2", "\n".join(lines))
        self.assertEqual(lines[-1], "s skip · j/k move · ? keys")
        # A long option wraps under its own text, never cut; one the rows cannot hold counts as hidden.
        lines, hidden = side.layout([self.item(1, options=[LONG_OPTION, "B: " + "word " * 20])], 0, {}, ["r1"], False,
                                    [], "", (40, 40))
        self.assertFalse(hidden)
        a = lines.index("1 ★ A: CI on demand plus a nightly run")
        self.assertEqual(lines[a:a + 3], ["1 ★ A: CI on demand plus a nightly run",
                                          "    on main, about ten to twenty minutes", "    a day"])
        self.assertTrue(lines[a + 3].startswith("2 B: word") and lines[a + 4].startswith("  word"), lines)
        self.assertFalse([line for line in lines if "…" in line and "word" in line], lines)
        self.assertTrue(side.layout([self.item(1, options=[LONG_OPTION, "B: " + "word " * 20])], 0, {}, ["r1"], False,
                                    [], "", (40, 9))[1])
        # A long Next line wraps at words, two rows at most.
        lines = self.render([self.item(1, options=[LONG_OPTION])], size=(40, 40))
        self.assertTrue(lines[2].endswith("…"), lines)
        self.assertEqual(lines[3], "needs you 1 · other 0")

    def test_it_never_draws_more_rows_than_the_pane_has_and_problems_win_them(self):
        lines = self.render([self.item(n) for n in range(1, 30)], size=(100, 10))
        self.assertLessEqual(len(lines), 9)
        lines = self.render([self.item(1)], problems=["p1", "p2", "p3"], note="n1\nn2\nn3\nn4", size=(100, 6))
        self.assertEqual(lines, ["n2", "n3", "n4", side.HIDDEN, "r reject · n note · s skip · ? keys"])

    def test_on_a_short_pane_the_selected_row_is_drawn(self):
        mine = [self.item(n) for n in range(1, 4)]
        for rows, problems in ((6, ()), (8, ("p1", "p2")), (5, ())):
            lines = self.render(mine, sel=2, problems=problems, size=(80, rows))
            self.assertLessEqual(len(lines), rows - 1)
            self.assertTrue(any(line.startswith("▶ ? question 3") for line in lines), (rows, lines))
            self.assertEqual(lines[-2 - len(problems):],
                             [*problems, side.HIDDEN, "r reject · n note · s skip · j/k move · ? keys"])

    def test_a_wide_task_is_cut_to_keep_ten_columns_for_the_title(self):
        row = self.render([self.item(1, task="t" * 70)], size=(80, 40))[4]
        self.assertLessEqual(len(row), 80)
        self.assertTrue(row.startswith("▶ ? question 1"), row)
        self.assertTrue(row.endswith("t…"), row)

    def test_a_list_cut_to_the_selected_row_has_no_more_row(self):
        mine = [self.item(n) for n in range(1, 5)]
        self.assertEqual([r[:14] for r in side.listing(mine, 2, 80, 1)], ["▶ ? question 3"])
        self.assertEqual([r[:14] for r in side.listing(mine, 2, 80, 2)], ["▶ ? question 3", "  +3 more"])

    def test_a_long_list_is_windowed_around_the_selection(self):
        lines = self.render([self.item(n) for n in range(1, 30)], sel=20, size=(100, 40))
        rows = [line for line in lines if line[2:4] == "? "]
        self.assertLessEqual(len(rows) + 1, 40 // 4)
        self.assertIn("▶ ? question 21", "\n".join(rows))
        self.assertIn(f"  +{29 - len(rows)} more", lines)

    def test_open_requests_come_from_cos_boards_renderer_given_the_ledgers_board(self):
        found = {"requests": [{"id": "req-1", "status": "pending", "owner": ["chief"], "title": "x" * 99}]}
        # Whole: the pane's own cut trims each line at a word.
        self.assertEqual(side.requests(found), ["chief:", "  req-1 pending " + "x" * 99])
        self.assertEqual(side.requests({"requests": []}), ["no open requests"])
        self.assertEqual(side.requests(None), ["ledger read failed: requests not shown"])

    def test_after_a_refresh_the_selection_follows_its_item_to_a_new_head_else_stays_at_its_place(self):
        a, b, c = self.item(1, kind="ready", sha="a" * 40), self.item(2), self.item(3)
        chosen = side.review_queue.instance(a)
        self.assertEqual(side.place([b, a, c], chosen, 2), 1)
        # The same PR at its next head.
        self.assertEqual(side.place([b, c, dict(a, sha="b" * 40)], chosen, 0), 2)
        # Gone (decided, skipped): the item at its place, or the last.
        self.assertEqual(side.place([b, c], chosen, 1), 1)
        self.assertEqual(side.place([b, c], chosen, 5), 1)
        self.assertEqual(side.place([], chosen, 1), 0)
        self.assertEqual(side.place([b, c], None, 1), 1)

    def test_a_skip_ends_when_the_item_moves_on_though_it_never_left_the_queue(self):
        # A ready PR skipped at one head, listed again at the next with no refresh in between that missed it.
        listed = [[self.item(1, kind="ready", sha="a" * 40, at="t1")], [self.item(1, kind="ready", sha="b" * 40, at="t2")]]
        real, side.review_queue.queue = side.review_queue.queue, lambda reads=None, read=None: (listed.pop(0), [], [], {})
        self.addCleanup(setattr, side.review_queue, "queue", real)
        passed = {side.review_queue.instance(self.item(1, kind="ready", sha="a" * 40, at="t1"))}
        mine, *_ = side.refresh("/s/cos-x", passed, None, {})
        self.assertEqual(mine, [])
        mine, *_ = side.refresh("/s/cos-x", passed, ([], {}), {})
        self.assertEqual([i["sha"] for i in mine], ["b" * 40])

    def test_a_passed_id_is_forgotten_once_the_queue_no_longer_lists_it(self):
        listed = [[self.item(1, kind="prompt"), self.item(2)], [self.item(2)], [self.item(1, kind="prompt")]]
        calls = []

        def queue(reads=None, read=None):
            calls.append((reads, read))
            return listed.pop(0), [], [], {}
        real, side.review_queue.queue = side.review_queue.queue, queue
        self.addCleanup(setattr, side.review_queue, "queue", real)
        passed, reads = {side.review_queue.instance(self.item(1, kind="prompt"))}, {"block:l": []}
        mine, *_ = side.refresh("/s/cos-x", passed, None, reads)
        self.assertEqual([i["id"] for i in mine], ["cos-x:ask:#2"])
        side.refresh("/s/cos-x", passed, ([], {}), reads)
        self.assertEqual(passed, set())
        mine, *_ = side.refresh("/s/cos-x", passed, ([], {}), reads)
        self.assertEqual([i["id"] for i in mine], ["cos-x:prompt:#1"])
        self.assertTrue(all(r is reads for r, _ in calls))


class Key(unittest.TestCase):
    """side.key reads one key from a pipe: a byte, or an escape sequence whole, never its bytes as keys."""

    def keys(self, data, n):
        r, w = os.pipe()
        self.addCleanup(os.close, r)
        os.write(w, data.encode())
        os.close(w)
        return [side.key(r) for _ in range(n)]

    def test_an_escape_sequence_is_one_key(self):
        for seq in ("\x1b[A", "\x1bOB", "\x1b[1;2A", "\x1b[15~"):
            self.assertEqual(self.keys(seq + "j", 2), [seq, "j"])
        # Two arrows in one read (a held key) are two keys; a lone ESC and an Alt key are one each.
        self.assertEqual(self.keys("\x1b[B\x1b[B", 2), ["\x1b[B", "\x1b[B"])
        self.assertEqual(self.keys("\x1b", 1), ["\x1b"])
        self.assertEqual(self.keys("\x1bxj", 2), ["\x1bx", "j"])


class Pane(unittest.TestCase):
    """cos side in a terminal, on a scratch ledger whose chief is this test's process."""

    GRACE = 0.2  # side.GRACE_S for the cases that only wait it out (side.py's is 1.5)

    def setUp(self):
        self.tmp = t = Path(tempfile.mkdtemp())
        bin_ = t / "bin"
        bin_.mkdir()
        stub(bin_, "ledger", f'#!/bin/sh\nexec {sys.executable} -c "import sys; sys.path.insert(0, {str(ROOT)!r}); '
                             f'from cos.ledger.cli import main; sys.exit(main())" "$@"\n')
        stub(bin_, "rex-agents", "#!/bin/sh\necho '{\"workers\": []}'\n")
        stub(bin_, "rex", "#!/bin/sh\nexit 1\n")
        stub(bin_, "reason-network", f'#!/bin/sh\ncase $1 in who) cat {t}/who ;; send) shift; echo "$*" >>{t}/sent ;; '
                                     f'esac\n')
        self.env = {k: v for k, v in os.environ.items() if k not in (*AGENT_VARS, "LEDGER_DIR", "CLAUDE_CODE_SESSION_ID")}
        # The fixture's ps shows a human's terminal to the human check (human.py).
        self.env.update(PATH=f"{bin_}:{ROOT / 'tests/fixtures/bin'}:{os.environ['PATH']}", COS_STATE=str(t / "state"),
                        XDG_STATE_HOME=str(t / "xdg"),
                        REASON_NETWORK=str(bin_ / "reason-network"), COS_RESTATE_ADMIN="http://127.0.0.1:9",
                        COS_RESTATE_INGRESS="http://127.0.0.1:9", CLAUDE_CONFIG_DIR=str(t / "claude"))
        self.ledger = t / "state/cos-x"
        self.ledger.mkdir(parents=True)
        (t / "state/cos-y").mkdir()
        (t / "state/cos-y/events.jsonl").write_text("")
        self.ask("Which port?")
        # The ledger's live chief: this process, its Claude Code registry naming conv-chief, on Reason as me/chief@m.
        pid = os.getpid()
        start = subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True,
                               env=dict(os.environ, TZ="UTC", LC_ALL="C")).stdout.strip()
        (t / "claude/sessions").mkdir(parents=True)
        (t / "claude/sessions" / f"{pid}.json").write_text(json.dumps({"pid": pid, "sessionId": "conv-chief"}))
        (self.ledger / "chief.json").write_text(json.dumps(
            {"procs": [{"pid": pid, "start": start, "config": str(t / "claude")}], "conv": "conv-chief"}))
        (t / "who").write_text(json.dumps({"person": "me", "sessions": [
            {"is_me": True, "status": "online", "address": "me/chief@m", "since": 1}]}))

    def ask(self, text, ledger=None, options=()):
        got = subprocess.run(["ledger", "ask", "-", text, "--to", "human", "--as", "driver",
                              *(a for o in options for a in ("--option", o))], capture_output=True,
                             text=True, env=dict(self.env, LEDGER_DIR=str(ledger or self.ledger)))
        self.assertEqual(got.returncode, 0, got.stderr)

    def log(self):
        return [json.loads(line) for line in (self.ledger / "events.jsonl").read_text().splitlines()]

    def side(self, columns=100, rows=40, env=None, patch=None, raw=None):
        """cos side on a terminal of columns x rows, after patch (Python run with side imported) if given; (write a
        key, the screen so far without escapes); raw, when given, gains the terminal's bytes as they come."""
        master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", rows, columns, 0, 0))
        code = f"import sys; sys.path.insert(0, {str(ROOT)!r}); from cos import cli; sys.exit(cli.main(sys.argv[1:]))"
        args, python = ["side", str(self.ledger)], sys.executable
        if patch:  # side.py itself, as cos side execs it: under the python3 its #! line finds on PATH
            code = (f"import sys; sys.path.insert(0, {str(ROOT / 'cos/bin')!r}); import side; {patch}; "
                    f"sys.exit(side.main(sys.argv[1:]))")
            args, python = args[1:], "python3"
        p = subprocess.Popen([python, "-c", code, *args], stdin=slave, stdout=slave,
                             stderr=slave, env=env or self.env, start_new_session=True)
        os.close(slave)
        out = [] if raw is None else raw

        def read():
            while True:
                try:
                    chunk = os.read(master, 4096)
                except OSError:
                    return
                if not chunk:
                    return
                out.append(chunk)
        threading.Thread(target=read, daemon=True).start()

        def stop():
            if p.poll() is None:
                p.kill()
            p.wait(timeout=10)
            os.close(master)
        self.addCleanup(stop)
        # Decoded whole: a read can end inside a character (▶ is three bytes).
        screen = lambda: re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", b"".join(out).decode(errors="replace")).replace("\r", "")
        return (lambda k: os.write(master, k.encode())), screen, p

    def until(self, check, seconds=60):  # it returns once check passes: the bound is for a loaded machine
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if check():
                return
            time.sleep(0.1)
        self.fail("timed out")

    def test_it_refuses_inside_an_agent_and_records_nothing(self):
        # One marker proves cos side runs the check; tests/test_human.py runs every marker through it.
        code = f"import sys; sys.path.insert(0, {str(ROOT)!r}); from cos import cli; sys.exit(cli.main(sys.argv[1:]))"
        got = subprocess.run([sys.executable, "-c", code, "side", str(self.ledger)], capture_output=True,
                             text=True, env=dict(self.env, CLAUDECODE="x"), stdin=subprocess.DEVNULL, timeout=60)
        self.assertEqual(got.returncode, 3, got.stderr)
        self.assertIn("only the human decides, and CLAUDECODE is set", got.stderr)
        self.assertFalse([e for e in self.log() if e["kind"] == "decision"])

    def test_the_merge_order_comes_from_the_ledger_and_restates_admin_with_no_gh_call_and_links_on_a_terminal(self):
        import http.server
        rows = [{"service_name": "PR", "service_key": pr_url(11), "key": "last",
                 "value_utf8": json.dumps(pr_last(11, "ship the merge order", ready=True))}]

        class Admin(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                self.rfile.read(int(self.headers["content-length"]))
                body = json.dumps({"rows": rows}).encode()
                self.send_response(200)
                self.send_header("content-type", "application/json")
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass
        admin = http.server.HTTPServer(("127.0.0.1", 0), Admin)
        threading.Thread(target=admin.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
        self.addCleanup(admin.server_close)
        self.addCleanup(admin.shutdown)
        # gh fails the test if called: it leaves a mark.
        stub(self.tmp / "bin", "gh", f"#!/bin/sh\ntouch {self.tmp}/gh-called\nexit 1\n")
        for args in (["new", "c", "Ship the merge order"], ["set", "c", f"pr={pr_url(11)}"]):
            got = subprocess.run(["ledger", *args, "--as", "driver"], capture_output=True, text=True,
                                 env=dict(self.env, LEDGER_DIR=str(self.ledger)))
            self.assertEqual(got.returncode, 0, got.stderr)
        env = dict(self.env, COS_RESTATE_ADMIN=f"http://127.0.0.1:{admin.server_port}")
        out = []
        _, screen, _ = self.side(env=env, raw=out)
        self.until(lambda: "MERGE ORDER (1)" in screen())
        plain = lambda: re.sub(r"\x1b\]8;;[^\x1b]*\x1b\\", "", screen())
        self.until(lambda: re.search(r" 1 #11 ship the merge order +ready", plain()))
        self.assertIn(f"\x1b]8;;{pr_url(11)}\x1b\\#11\x1b]8;;\x1b\\".encode(), b"".join(out))
        # The human rejects it at its head: the next draw, on that ledger event, says so.
        got = subprocess.run(["ledger", "decide", "c", "reject", "--id", "cos-x:ready:c", "--kind", "ready",
                              "--sha", "a" * 40, "--reason", "not yet", "--as", "driver"], capture_output=True,
                             text=True, env=dict(self.env, LEDGER_DIR=str(self.ledger)))
        self.assertEqual(got.returncode, 0, got.stderr)
        self.until(lambda: re.search(r" 1 #11 ship the merge order +sent back", plain()), seconds=side.READ_S / 4)
        self.assertFalse((self.tmp / "gh-called").exists())

    def test_a_ledger_event_shows_in_the_pane_without_waiting_for_restate(self):
        # Its ledgers are the ones beside its own, whatever COS_STATE says.
        _, screen, _ = self.side(env=dict(self.env, COS_STATE=str(self.tmp / "elsewhere")))
        self.until(lambda: "Which port?" in screen())
        self.assertIn("other ledgers: 0", screen())
        self.ask("Deploy now?")
        self.until(lambda: "Deploy now?" in screen(), seconds=side.READ_S / 4)
        self.ask("Rotate keys?", ledger=self.tmp / "state/cos-y")
        self.until(lambda: "other ledgers: 1 (cos-y 1)" in screen(), seconds=side.READ_S / 4)

    def test_on_a_claude_code_chiefs_ledger_it_shows_the_to_do_and_decides_nothing(self):
        # A chief.json with asks is a Claude Code chief's whose hooks read its questions: it asks the decisions.
        rec = json.loads((self.ledger / "chief.json").read_text())
        rec["asks"] = True
        (self.ledger / "chief.json").write_text(json.dumps(rec))
        # Every ledger's decisions, read-only, each with its ledger and age; past COS_ASK_AFTER_MIN (0 here) marked
        # with ! and bold red on the terminal.
        self.ask("Rotate keys?", ledger=self.tmp / "state/cos-y")
        out = []
        press, screen, p = self.side(env=dict(self.env, COS_ASK_AFTER_MIN="0"), patch=f"side.GRACE_S = {self.GRACE}",
                                     raw=out)
        self.until(lambda: "1 here: answered in the chief, or `cos queue --next`" in screen())
        self.until(lambda: re.search(r"WAITING ON YOU \(2\) +! past 0m: 2", screen()))
        self.until(lambda: re.search(r"! +\d+s  cos-x  \? Which port\?", screen()))
        self.assertRegex(screen(), r"! +\d+s  cos-y  \? Rotate keys\?")
        self.assertRegex(b"".join(out).decode(errors="replace"), r"\x1b\[1;31m! +\d+s  cos-\w  \? ")
        time.sleep(self.GRACE)
        for k in ("a", "\n", "1", "r", "j"):
            press(k)
        time.sleep(1)
        self.assertNotIn("reason: ", screen())
        self.assertFalse([e for e in self.log() if e["kind"] == "decision"])
        press("q")
        self.assertEqual(p.wait(timeout=10), 0)

    def test_a_key_decides_the_top_item_through_decide_and_the_asker_gets_it(self):
        # A wider grace for a loaded machine: at 1.5 s the a below came after it under make test's load.
        # SIGUSR1 ends it once the a is refused, so the test does not wait it out.
        press, screen, p = self.side(patch="side.GRACE_S = 10; import signal; "
                                           "signal.signal(signal.SIGUSR1, lambda *_: setattr(side, 'GRACE_S', 0))")
        self.until(lambda: "Which port?" in screen())
        # A key as the item comes to the top was meant for the one before: it is not applied.
        press("a")
        self.until(lambda: "cos-x:ask:#1 just came to the selection: read it, then press again" in screen())
        self.assertFalse([e for e in self.log() if e["kind"] == "decision"])
        p.send_signal(signal.SIGUSR1)
        press("r")
        self.until(lambda: "reason: " in screen())
        press("use 8081\n")
        self.until(lambda: "told the chief: sent to its session" in screen())
        decision, = [e for e in self.log() if e["kind"] == "decision"]
        self.assertEqual((decision["item"], decision["verdict"], decision["reason"], decision["by"]),
                         ("cos-x:ask:#1", "reject", "use 8081", "human"))
        self.assertIn("me/chief@m", (self.tmp / "sent").read_text())
        self.assertIn("use 8081", (self.tmp / "sent").read_text())
        self.until(lambda: "Nothing needs you" in screen())
        self.assertIsNone(p.poll())
        press("q")
        self.assertEqual(p.wait(timeout=60), 0)

    def test_an_escape_sequence_that_is_no_move_decides_nothing_and_leaves_the_selection(self):
        self.ask("Deploy now?", options=["1: yes", "2: no", "3: later", "4: never", "5: ask again"])
        press, screen, _ = self.side(patch=f"side.GRACE_S = {self.GRACE}")
        self.until(lambda: "▶ ? Which port?" in screen())
        press("j")  # to the ask with options, where a stray 2 or 5 would approve
        self.until(lambda: "▶ ? Deploy now?" in screen())
        time.sleep(self.GRACE)
        for name, seq in (("Shift+Up", "\x1b[1;2A"), ("F5", "\x1b[15~")):
            press(seq)
            self.until(lambda: f"key ESC{seq[1:]} does nothing here" in screen())
            self.assertTrue(screen().rsplit("▶", 1)[1].startswith(" ? Deploy now?"), name)
        press("k")  # a key after them still reads as itself
        self.until(lambda: screen().rsplit("▶", 1)[1].startswith(" ? Which port?"))
        self.assertFalse([e for e in self.log() if e["kind"] == "decision"])

    def test_on_a_pane_too_short_for_an_asks_options_enter_the_digits_and_a_decide_nothing(self):
        self.ask("Deploy now?", options=["1: yes", "2: no", "3: later", "4: never"])
        press, screen, _ = self.side(columns=107, rows=9, patch=f"side.GRACE_S = {self.GRACE}")
        self.until(lambda: "▶ ? Which port?" in screen())
        press("j")
        self.until(lambda: side.HIDDEN in screen())
        time.sleep(self.GRACE)
        press("1")
        self.until(lambda: "options hidden: enlarge the pane to choose one; nothing recorded" in screen())
        press("\n")
        press("a")
        press("x")  # read after the Enter and the a: once its note shows, the Enter was refused or recorded
        self.until(lambda: "key 'x' does nothing here" in screen())
        self.assertFalse([e for e in self.log() if e["kind"] == "decision"])

    def test_j_and_the_arrows_move_the_selection_a_key_acts_on_it_and_question_mark_shows_the_keys(self):
        self.ask("Deploy now?")
        press, screen, _ = self.side(patch=f"side.GRACE_S = {self.GRACE}")
        self.until(lambda: "▶ ? Which port?" in screen())
        time.sleep(self.GRACE)  # the first draw's grace: a move is not held by it, a decision is
        press("j")
        self.until(lambda: "▶ ? Deploy now?" in screen())
        press("\x1b[A")
        self.until(lambda: screen().count("▶ ? Which port?") >= 2)
        press("\x1b[B")
        self.until(lambda: screen().count("▶ ? Deploy now?") >= 2)
        press("\x1bOA")
        self.until(lambda: screen().count("▶ ? Which port?") >= 3)
        press("\x1bOB")
        self.until(lambda: screen().count("▶ ? Deploy now?") >= 3)
        press("r")
        self.until(lambda: "reason: " in screen())
        press("not today\n")
        self.until(lambda: "told the chief: sent to its session" in screen())
        decision, = [e for e in self.log() if e["kind"] == "decision"]
        self.assertEqual((decision["item"], decision["verdict"], decision["reason"]),
                         ("cos-x:ask:#2", "reject", "not today"))
        # The item at its place is selected next: the one left.
        self.until(lambda: screen().count("▶ ? Which port?") >= 4)
        press("?")
        self.until(lambda: "KEYS  any key closes this" in screen())
        # The next key only closes it: an a here approves nothing.
        press("a")
        self.until(lambda: screen().split("KEYS  any key closes this")[-1].count("cos-x:ask:#1 · task -") >= 1)
        self.assertEqual(len([e for e in self.log() if e["kind"] == "decision"]), 1)
        # t, the to-do's old toggle, does nothing and points at ?.
        time.sleep(self.GRACE)  # #1 came to the selection after the decision: its grace first
        press("t")
        self.until(lambda: "key 't' does nothing here: ? shows the keys" in screen())
        self.assertEqual(len([e for e in self.log() if e["kind"] == "decision"]), 1)


if __name__ == "__main__":
    unittest.main()
