"""Covers scripts/wake_triage.py on a hand-written transcript in a temp config home: WAKE parsing and its items, one
label of each kind, a held push and a settled peer hand-off, and `score` on the rows."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
URL = "https://github.com/o/r/pull/7"
CWD = "/w/r/.worktrees/feat"
CODEX = ("thread: src/a.py:3 chatgpt-codex-connector: **<sub><sub>![P2 Badge](https://img.shields.io/badge/P2-yellow)"
         f"</sub></sub>  Guard the empty list** {URL}#discussion_r11")
TAIL = f"do: reply; push once, then end your turn.\ncos unwatch {URL} stops these."


def at(minute):
    return f"2026-11-30T10:{minute:02d}:00.000Z"


def wake(mid, minute, body, sha="abc1234", flags="review-threads"):
    text = (f'Another Claude session sent a message:\n<reason-message from="m/terminal" agent="cli" id="{mid}">\n'
            f"WAKE {flags} · PR #7 @ {sha}\n{body}\n{TAIL}\n</reason-message>")
    return {"type": "user", "timestamp": at(minute), "cwd": CWD, "gitBranch": "feat", "origin": {"kind": "peer"},
            "message": {"role": "user", "content": text}}


def prompt(minute, text, kind):
    return {"type": "user", "timestamp": at(minute), "cwd": CWD, "gitBranch": "feat", "origin": {"kind": kind},
            "message": {"role": "user", "content": text}}


def tool(mid, minute, name, inp, result, usage=None):
    """One assistant call holding one tool use, then its result."""
    u = usage or {"input_tokens": 10, "cache_read_input_tokens": 1000, "cache_creation_input_tokens": 0,
                  "output_tokens": 2}
    tid = f"t-{mid}"
    return [{"type": "assistant", "timestamp": at(minute), "cwd": CWD, "gitBranch": "feat",
             "message": {"id": mid, "role": "assistant", "usage": u,
                         "content": [{"type": "tool_use", "id": tid, "name": name, "input": inp}]}},
            {"type": "user", "timestamp": at(minute), "cwd": CWD, "gitBranch": "feat",
             "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": tid, "content": result}]}}]


def bash(mid, minute, command, result, **kw):
    return tool(mid, minute, "Bash", {"command": command}, result, **kw)


PUSH = "To github.com:o/r.git\n   abc1234..def5678  feat -> feat\n"
RECORDS = [
    # change: an Edit of the thread's path, a commit and a push.
    wake("W1", 0, CODEX),
    *tool("m1", 1, "Edit", {"file_path": f"{CWD}/src/a.py", "old_string": "a", "new_string": "b"}, "ok",
          usage={"input_tokens": 100, "cache_read_input_tokens": 2000, "cache_creation_input_tokens": 40,
                 "output_tokens": 10}),
    wake("W1", 2, CODEX),  # the same delivery shown again stays in its window
    *bash("m2", 2, "git commit -qam 'Guard the empty list'", ""),
    *bash("m3", 3, "git push", PUSH),
    wake("C1", 5, "failed: test https://ci/1", flags="ci-failed"),  # no review wake
    # answer: a bot review body only, answered with cos ack.
    wake("W2", 10, f"review: corgea-security: Automated review risk: 1/5. {URL}#pullrequestreview-5",
         flags="pr-comments"),
    *bash("m4", 11, f'cos ack --ask {URL} "risk 1/5, no findings"', "acked"),
    # nothing: a human thread, then the human types something else.
    wake("W3", 20, f"thread: src/b.py:9 alice: why not a set? {URL}#discussion_r22"),
    prompt(21, "unrelated question", "human"),
    # change: a peer prompt before any work does not end the window; the edit and commit come after it, the human
    # interrupts, and the push held until then still counts.
    wake("W4", 30, f"thread: src/c.py:1 corgea-security: nitpick: name it {URL}#discussion_r33", sha="def5678"),
    prompt(31, '<reason-message from="m/chief" agent="claude-code" id="P1">\nalso a note\n</reason-message>', "peer"),
    *tool("m5", 32, "Edit", {"file_path": f"{CWD}/src/c.py", "old_string": "x", "new_string": "y"}, "ok"),
    *bash("m6", 33, "git commit -qam y", ""),
    prompt(34, "hold the push a moment", "human"),
    *bash("m10", 35, "git push -q", ""),
    # answer, then a peer hands over other work that pushes: the wake was settled, so the push is not its.
    wake("W5", 40, f"thread: src/d.py:2 corgea: :orange_circle: **Medium** · Quality — x {URL}#discussion_r44",
         sha="0123456", flags="ci-failed+review-threads"),
    *bash("m7", 41, f"gh api repos/o/r/pulls/7/comments/44/replies -f body='Declined: x cannot happen'", "{}"),
    prompt(42, '<reason-message from="m/chief" agent="claude-code" id="P2">\nnew task\n</reason-message>', "peer"),
    *tool("m8", 43, "Write", {"file_path": f"{CWD}/src/e.py", "content": "e"}, "ok"),
    *bash("m9", 44, "git commit -qam e && git push", PUSH),
]


class WakeTriageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        home = Path(cls.tmp.name) / "claude"
        (home / "projects" / "-w-r").mkdir(parents=True)
        with open(home / "projects" / "-w-r" / "s1.jsonl", "w") as fh:
            fh.writelines(json.dumps(r) + "\n" for r in RECORDS)
        cls.out = Path(cls.tmp.name) / "wakes.jsonl"
        subprocess.run([sys.executable, "scripts/wake_triage.py", "rebuild", "--home", str(home), "--out",
                        str(cls.out)], cwd=ROOT, check=True, stdout=subprocess.PIPE)
        cls.rows = {r["id"]: r for r in map(json.loads, cls.out.read_text().splitlines())}

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_review_wakes_only_each_delivery_once(self):
        self.assertEqual(sorted(self.rows), ["W1", "W2", "W3", "W4", "W5"])

    def test_header_and_items(self):
        w = self.rows["W1"]
        self.assertEqual((w["repo"], w["pr"], w["sha7"], w["flags"], w["mixed"]),
                         ("o/r", 7, "abc1234", ["review-threads"], False))
        self.assertEqual(w["items"], [{
            "kind": "thread", "author": "chatgpt-codex-connector", "author_class": "codex", "priority": "P2",
            "path": "src/a.py", "line": "3", "url": f"{URL}#discussion_r11", "latest": "",
            "body": "**<sub><sub>![P2 Badge](https://img.shields.io/badge/P2-yellow)</sub></sub>  Guard the empty list**"}])
        review = self.rows["W2"]["items"][0]
        self.assertEqual((review["kind"], review["author_class"], review["body"]),
                         ("review", "other-bot", "Automated review risk: 1/5."))
        self.assertEqual(self.rows["W3"]["items"][0]["author_class"], "human")
        self.assertEqual(self.rows["W4"]["items"][0]["priority"], "nitpick")
        self.assertEqual(self.rows["W5"]["items"][0]["priority"], "medium")
        self.assertTrue(self.rows["W5"]["mixed"])

    def test_one_label_of_each_kind(self):
        self.assertEqual({k: (w["label"], w["item_labels"]) for k, w in self.rows.items()}, {
            "W1": ("change", ["changed"]), "W2": ("answer", ["answered"]), "W3": ("nothing", ["nothing"]),
            "W4": ("change", ["changed"]), "W5": ("answer", ["answered"])})
        self.assertEqual(self.rows["W2"]["did"]["ack_text"], "risk 1/5, no findings")
        self.assertEqual(self.rows["W1"]["did"]["edited_paths"], [f"{CWD}/src/a.py"])

    def test_window_units_end_at_the_next_prompt(self):
        # m1: 100 + 2000 * 0.1 + 40 * 1.25 + 10 * 5 = 400; m2 and m3: 10 + 100 + 10 = 120 each.
        self.assertEqual(self.rows["W1"]["window"]["units"], 640)
        self.assertEqual(self.rows["W1"]["window"]["calls"], 3)
        self.assertEqual(self.rows["W3"]["window"]["end"], "prompt")
        self.assertEqual(self.rows["W5"]["window"]["end"], "peer")
        self.assertEqual(self.rows["W4"]["window"]["end"], "prompt")
        self.assertEqual(self.rows["W4"]["did"]["pushed_later_at"], at(35))

    def test_score_prints_rules(self):
        out = subprocess.run([sys.executable, "scripts/wake_triage.py", "score", "--in", str(self.out), "--set", "all"],
                             cwd=ROOT, check=True, stdout=subprocess.PIPE, text=True).stdout
        line = next(x for x in out.splitlines() if x.startswith("| low-risk-bot-summary |"))
        self.assertEqual(line.split(" | ")[1:4], ["1", "0", "0"])  # W2 skipped, no wrong skip


if __name__ == "__main__":
    unittest.main()
