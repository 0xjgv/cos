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
    return f"2026-11-30T{10 + minute // 60}:{minute % 60:02d}:00.000Z"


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
    wake("W1", 0, CODEX),
    *tool("m1", 1, "Edit", {"file_path": f"{CWD}/src/a.py", "old_string": "a", "new_string": "b"}, "ok",
          usage={"input_tokens": 100, "cache_read_input_tokens": 2000, "cache_creation_input_tokens": 40,
                 "output_tokens": 10}),
    wake("W1", 2, CODEX),
    *bash("m2", 2, "git commit -qam 'Guard the empty list'", ""),
    *bash("m3", 3, "git push", PUSH),
    wake("C1", 5, "failed: test https://ci/1", flags="ci-failed"),
    wake("W2", 10, f"review: corgea-security: Automated review risk: 1/5. {URL}#pullrequestreview-5",
         flags="pr-comments"),
    *bash("m4", 11, f'cos ack --ask {URL} "risk 1/5, no findings"', "acked"),
    wake("W3", 20, f"thread: src/b.py:9 alice: why not a set? {URL}#discussion_r22"),
    prompt(21, "unrelated question", "human"),
    wake("W4", 30, f"thread: src/c.py:1 corgea-security: nitpick: name it {URL}#discussion_r33", sha="def5678"),
    prompt(31, '<reason-message from="m/chief" agent="claude-code" id="P1">\nalso a note\n</reason-message>', "peer"),
    *tool("m5", 32, "Edit", {"file_path": f"{CWD}/src/c.py", "old_string": "x", "new_string": "y"}, "ok"),
    *bash("m6", 33, "git commit -qam y", ""),
    prompt(34, "hold the push a moment", "human"),
    *bash("m10", 35, "git push -q", ""),
    wake("W5", 40, f"thread: src/d.py:2 corgea: :orange_circle: **Medium** · Quality — x {URL}#discussion_r44",
         sha="0123456", flags="ci-failed+review-threads"),
    *bash("m7", 41, f"gh api repos/o/r/pulls/7/comments/44/replies -f body='Declined: x cannot happen'", "{}"),
    prompt(42, '<reason-message from="m/chief" agent="claude-code" id="P2">\nnew task\n</reason-message>', "peer"),
    *tool("m8", 43, "Write", {"file_path": f"{CWD}/src/e.py", "content": "e"}, "ok"),
    *bash("m9", 44, "git commit -qam e && git push", PUSH),
    wake("W6", 50, f"thread: src/f.py:4 alice: and here? {URL}#discussion_r66"),
    *tool("m11", 51, "Write", {"file_path": "/tmp/reply.sh", "content": "echo draft"}, "ok"),
    *bash("m12", 52, "bash /tmp/reply.sh", "draft"),
    prompt(53, "something else", "human"),
    *tool("m13", 54, "Write", {"file_path": "/tmp/reply.sh",
                               "content": "gh api repos/o/r/pulls/7/comments/66/replies -f body=done"}, "ok"),
]


def rebuild(tmp, sessions):
    """Each session's records as one transcript in a temp config home, rebuilt: the rows by id, and the out file."""
    home = Path(tmp) / "claude"
    (home / "projects" / "-w-r").mkdir(parents=True)
    for name, records in sessions.items():
        with open(home / "projects" / "-w-r" / f"{name}.jsonl", "w") as fh:
            fh.writelines(json.dumps(r) + "\n" for r in records)
    out = Path(tmp) / "wakes.jsonl"
    subprocess.run([sys.executable, "scripts/wake_triage.py", "rebuild", "--home", str(home), "--out", str(out)],
                   cwd=ROOT, check=True, stdout=subprocess.PIPE)
    return {r["id"]: r for r in map(json.loads, out.read_text().splitlines())}, out


def score(out):
    """`score --set all` on the out file: its text, and each rule's cells by rule name."""
    text = subprocess.run([sys.executable, "scripts/wake_triage.py", "score", "--in", str(out), "--set", "all"],
                          cwd=ROOT, check=True, stdout=subprocess.PIPE, text=True).stdout
    table = text.partition("\nRules on ")[2].splitlines()[3:]
    return text, {c[0]: c[1:] for c in ([x.strip() for x in line.strip("|").split("|")] for line in table)}


class WakeTriageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.rows, cls.out = rebuild(cls.tmp.name, {"s1": RECORDS})

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_review_wakes_only_each_delivery_once(self):
        self.assertEqual(sorted(self.rows), ["W1", "W2", "W3", "W4", "W5", "W6"])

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
            "W4": ("change", ["changed"]), "W5": ("answer", ["answered"]), "W6": ("nothing", ["nothing"])})
        self.assertEqual(self.rows["W2"]["did"]["ack_text"], "risk 1/5, no findings")
        self.assertEqual(self.rows["W1"]["did"]["edited_paths"], [f"{CWD}/src/a.py"])

    def test_window_units_end_at_the_next_prompt(self):
        m1, m2_or_m3 = 100 + 2000 * 0.1 + 40 * 1.25 + 10 * 5, 10 + 1000 * 0.1 + 2 * 5
        self.assertEqual(self.rows["W1"]["window"]["units"], m1 + 2 * m2_or_m3)
        self.assertEqual(self.rows["W1"]["window"]["calls"], 3)
        self.assertEqual(self.rows["W3"]["window"]["end"], "prompt")
        self.assertEqual(self.rows["W5"]["window"]["end"], "peer")
        self.assertEqual(self.rows["W4"]["window"]["end"], "prompt")
        self.assertEqual(self.rows["W4"]["did"]["pushed_later_at"], at(35))

    def test_score_prints_rules(self):
        _, rules = score(self.out)
        self.assertEqual(rules["low-risk-bot-summary"][:3], ["1", "0", "0"])


RESOLVE = """mutation{resolveReviewThread(input:{threadId:"PRRT_1"}){thread{isResolved}}}"""
REPLY = ("mutation($t:ID!,$b:String!){addPullRequestReviewThreadReply(input:{pullRequestReviewThreadId:$t,body:$b})"
         "{comment{id}}}")
MENTIONS = [
    wake("M1", 0, CODEX),
    *bash("r1", 1, "rg -n 'resolveReviewThread|addPullRequestReviewThreadReply' scripts/", "scripts/r.sh:3"),
    *bash("r2", 2, "gh api repos/o/r/pulls/7/comments/11/replies --jq '.[].body' | grep -c 'Fixed in abc1234'", "0"),
    *bash("r3", 3, "gh api -X GET repos/o/r/pulls/7/comments/11/replies -f per_page=100", "[]"),
    *bash("r4", 4, "mkdir -p .cos/replies && cd .cos/replies && cat r1.md", "Declined"),
    *bash("r5", 5, "gh api graphql -f query='mutation{unresolveReviewThread(input:{threadId:\"PRRT_1\"})"
          "{thread{id}}}'", "{}"),
    *tool("r6", 6, "Write", {"file_path": "/tmp/notes.py",
                             "content": 'print("next: gh pr comment, then a mutation that runs resolveReviewThread")'},
          "ok"),
    *bash("r7", 7, "python3 /tmp/notes.py", "next"),
    *bash("r8", 8, "ledger say x 'replied with addPullRequestReviewThreadReply, then resolveReviewThread'", ""),
]
BOTH = REPLY[:-1] + " resolveReviewThread(input:{threadId:$t}){thread{isResolved}}}"
RESOLVE_T = "mutation($t:ID!){resolveReviewThread(input:{threadId:$t}){thread{isResolved}}}"


def script(name, text, run):
    """A Write of a script at minute m, then the command that runs it a minute later."""
    return lambda m: [*tool(f"w{m}", m, "Write", {"file_path": name, "content": text}, "ok"),
                      *bash(f"x{m}", m + 1, run, "")]


# Each way a session sends a reply or a resolve, one wake apiece: (name, its window's tool uses at minute m, replied,
# resolved).
WRITES = [
    ("a shell GraphQL reply and resolve",
     lambda m: bash(f"w{m}", m, f"gh api graphql -f query='{BOTH}' -f t=PRRT_1 -f b='Declined: x'", "{}"), True, True),
    ("gh pr comment", lambda m: bash(f"w{m}", m, "gh pr comment 7 --body 'Declined: x'", ""), True, False),
    ("a REST reply on the review comments endpoint",
     lambda m: bash(f"w{m}", m, "gh api repos/o/r/pulls/7/comments -X POST -F in_reply_to=11 "
                    "-f body='Declined: x'", "{}"), True, False),
    ("a shell function's GraphQL reply past a line continuation",
     lambda m: bash(f"w{m}", m, f"reply(){{ \\\ngh api graphql -f query='{REPLY}' -f t=\"$1\" -f b=\"$2\"; }}; "
                    "reply PRRT_1 'Declined: x'", "{}"), True, False),
    ("a bash -c GraphQL resolve",
     lambda m: bash(f"w{m}", m, f"bash -c 'gh api graphql -f query=\"{RESOLVE_T}\" -f t=PRRT_1'", "{}"), False, True),
    ("an inline Python heredoc's GraphQL resolve",
     lambda m: bash(f"w{m}", m, "python3 - <<'EOF'\nimport subprocess\n"
                    f"subprocess.run([\"gh\", \"api\", \"graphql\", \"-f\", 'query={RESOLVE}'])\nEOF", ""),
     False, True),
    ("a Python script's GraphQL resolve", script("/tmp/resolve.py", 'import subprocess\nsubprocess.run(["gh", "api", '
                                                 f'"graphql", "-f", \'query={RESOLVE}\'], check=True)',
                                                 "python3 /tmp/resolve.py"), False, True),
    ("a Python script's REST reply", script("/tmp/reply.py", 'import subprocess\nfor c in (11,):\n    subprocess.run(['
                                            '"gh", "api", "-X", "POST", f"repos/o/r/pulls/7/comments/{c}/replies", '
                                            '"-f", "body=Declined: x"])', "python3 /tmp/reply.py"), True, False),
    ("a Python script's gh pr comment", script("/tmp/comment.py", 'import subprocess\nsubprocess.run(["gh", "pr", '
                                               '"comment", "7", "--body", "Declined: x"])', "python3 /tmp/comment.py"),
     True, False),
    ("a script a heredoc makes and runs in one call, after a record stamped a millisecond later",
     lambda m: [{"type": "attachment", "timestamp": at(m).replace(".000Z", ".001Z"), "attachment": {"type": "todo"}},
                *bash(f"w{m}", m, "cat > r.sh <<'EOF'\ngh api repos/o/r/pulls/7/comments/11/replies -f body=\"$1\"\n"
                      "EOF\nbash r.sh 'Declined: x'", "{}")], True, False),
    ("a sed copy of that script", lambda m: bash(f"w{m}", m, "sed 's/x/y/' r.sh > r2.sh && bash r2.sh x", "{}"), True,
     False),
]
SENT = [r for n, (_, uses, _, _) in enumerate(WRITES) for r in [wake(f"S{n}", 5 * n, CODEX), *uses(5 * n + 1)]]


class ReviewWriteTests(unittest.TestCase):
    """A reply or a resolve counts only when a command or the script it runs writes it."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.rows, _ = rebuild(cls.tmp.name, {"s1": MENTIONS, "s2": SENT})

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def did(self, mid):
        d = self.rows[mid]["did"]
        return self.rows[mid]["label"], d["replied"], d["resolved"], d["fixed_ids"]

    def test_reads_and_mentions_write_nothing(self):
        self.assertEqual(self.did("M1"), ("nothing", False, False, []))

    def test_each_way_to_send_counts(self):
        for n, (name, _, replied, resolved) in enumerate(WRITES):
            with self.subTest(name):
                self.assertEqual(self.did(f"S{n}"), ("answer", replied, resolved, []))


PUSH_LATER = [
    wake("H1", 0, CODEX),
    *tool("h1", 1, "Edit", {"file_path": f"{CWD}/src/a.py", "old_string": "a", "new_string": "b"}, "ok"),
    *bash("h2", 2, "git commit -qam 'Guard the empty list'", ""),
    prompt(3, "hold the push until I say", "human"),
    wake("H2", 30, CODEX),
    *bash("h3", 40, "git push", PUSH),
    wake("H3", 45, CODEX),
]
ANSWERED = [
    wake("K1", 0, CODEX),
    *bash("k1", 1, "gh api repos/o/r/pulls/7/comments/11/replies -f body='Declined: the list is never empty'", "{}"),
]
FIRST_TO_ANOTHER = [wake("K2", 10, CODEX)]


class HistoryTests(unittest.TestCase):
    """An earlier wake counts for a later one only once its outcome happened, and a redelivery is to one session."""

    @classmethod
    def setUpClass(cls):
        cls.held, cls.shared = tempfile.TemporaryDirectory(), tempfile.TemporaryDirectory()
        cls.held_rows, cls.held_out = rebuild(cls.held.name, {"s1": PUSH_LATER})
        cls.shared_rows, cls.shared_out = rebuild(cls.shared.name, {"s1": ANSWERED, "s2": FIRST_TO_ANOTHER})

    @classmethod
    def tearDownClass(cls):
        cls.held.cleanup()
        cls.shared.cleanup()

    def test_done_at_is_when_the_outcome_happened(self):
        self.assertEqual((self.held_rows["H1"]["label"], self.held_rows["H1"]["did"]["done_at"]), ("change", at(40)))
        self.assertEqual((self.shared_rows["K1"]["label"], self.shared_rows["K1"]["did"]["done_at"]), ("answer", at(1)))
        self.assertEqual((self.shared_rows["K2"]["label"], self.shared_rows["K2"]["did"]["done_at"]), ("nothing", None))

    def test_an_answer_after_a_wake_arrived_does_not_skip_it(self):
        _, rules = score(self.held_out)
        self.assertEqual(rules["redelivered-key-answered"][0], "1")
        self.assertEqual(rules["items-seen-answered"][0], "1")

    def test_a_first_delivery_to_another_session_is_not_a_redelivery(self):
        text, rules = score(self.shared_out)
        self.assertIn("keys delivered more than once: 0, extra deliveries 0", text)
        self.assertEqual(rules["redelivered-key-answered"][0], "0")
        self.assertEqual(rules["items-seen-answered"][0], "1")


if __name__ == "__main__":
    unittest.main()
