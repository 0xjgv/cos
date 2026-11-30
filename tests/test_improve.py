"""Covers `cos improve` (cos/bin/improve.py) on synthetic transcripts in temp config homes, a stub gh and a stub
claude: the typed-turn rule, the product and overhead split, the change join and guardrails in metrics, the miner's
cache, budget cap and failures, the sample's strata and the score's precision and weighted recall."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "cos" / "bin" / "improve.py"


def monday(weeks_back):
    """Monday 00:00 UTC of the ISO week `weeks_back` complete weeks ago."""
    today = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    return today - timedelta(days=today.weekday(), weeks=weeks_back)


def iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%S.000Z")


def week(dt):
    y, w, _ = dt.isocalendar()
    return f"{y}-W{w:02d}"


LAST = monday(1) + timedelta(days=2, hours=10)  # inside the last complete week
NOW = datetime.now(timezone.utc) - timedelta(minutes=5)  # inside the miner's window


def user(uuid, text, cwd, branch, at, kind="human", **extra):
    return {"type": "user", "uuid": uuid, "isSidechain": False, "cwd": cwd, "gitBranch": branch, "timestamp": iso(at),
            "message": {"role": "user", "content": text}, **({"origin": {"kind": kind}} if kind else {}), **extra}


def reply(mid, text, cwd, branch, at, out=10):
    return {"type": "assistant", "isSidechain": False, "cwd": cwd, "gitBranch": branch, "timestamp": iso(at),
            "message": {"id": mid, "role": "assistant", "content": [{"type": "text", "text": text}],
                        "usage": {"input_tokens": 100, "cache_read_input_tokens": 0,
                                  "cache_creation_input_tokens": 0, "output_tokens": out}}}


def pr(repo, n, merged, title="t", branch="b", body="", requested=0):
    return {"url": f"https://github.com/{repo}/pull/{n}", "number": n, "title": title, "body": body,
            "headRefName": branch, "mergedAt": merged.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "repository": {"nameWithOwner": repo}, "reviews": {"totalCount": requested}}


class Improve(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        t = self.tmp
        for repo in ("doghouse", "cos"):
            (t / "code" / repo).mkdir(parents=True)
            subprocess.run(["git", "-C", str(t / "code" / repo), "init", "-q"], check=True)
        (t / "code" / "doghouse" / ".worktrees" / "feat-x").mkdir(parents=True)
        self.dog = str(t / "code" / "doghouse")
        self.wt = self.dog + "/.worktrees/feat-x"
        self.cosrepo = str(t / "code" / "cos")
        bin_ = t / "bin"
        bin_.mkdir()
        (bin_ / "gh").write_text(f"""#!{sys.executable}
import json, sys
open({str(t / 'gh-calls')!r}, "a").write(json.dumps(sys.argv[1:]) + "\\n")
kv = dict(a.split("=", 1) for a in sys.argv[1:] if "=" in a and not a.startswith("query="))
prs = json.load(open({str(t / 'prs.json')!r}))
repo = kv["q"].split()[0][len("repo:"):]
mine = [p for p in prs if p["repository"]["nameWithOwner"] == repo]
first = "after" not in kv
page = mine[:2] if first else mine[2:]
more = first and len(mine) > 2
print(json.dumps({{"data": {{"search": {{"pageInfo": {{"hasNextPage": more, "endCursor": "c1"}}, "nodes": page}}}}}}))
""")
        (bin_ / "claude").write_text(f"""#!{sys.executable}
import json, os, sys
args = sys.argv[1:]
open({str(t / 'claude-calls')!r}, "a").write(json.dumps(args) + "\\n")
text = sys.stdin.read()
open({str(t / 'claude-stdin')!r}, "a").write(text + "\\0")
if os.path.exists({str(t / 'claude-garbage')!r}):
    print("not json"); sys.exit(1)
items = json.loads(text.split("Items:\\n", 1)[1].rsplit("\\n\\nAnswer", 1)[0])
out = []
for x in items:
    if "wrong" in x["text"] or x["text"].startswith("lesson:"):
        out.append({{"id": x["id"], "type": "correction", "did": "d", "wanted": "w", "rule": "none",
                    "theme": "Misread intent or requirement", "replay": "r"}})
    else:
        out.append({{"id": x["id"], "type": "question"}})
print(json.dumps({{"result": "```json\\n" + json.dumps(out) + "\\n```", "total_cost_usd": 0.1}}))
""")
        for f in ("gh", "claude"):
            (bin_ / f).chmod(0o755)
        (t / "prs.json").write_text("[]")
        self.env = {k: v for k, v in os.environ.items() if k not in ("LEDGER_DIR", "LEDGER_AS", "COS_LEAD_CONFIG")
                    and not k.startswith("CLAUDE")}
        self.env.update(PATH=f"{bin_}:{os.environ['PATH']}", HOME=str(t / "home"), COS_STATE=str(t / "state"),
                        CLAUDE_CONFIG_DIR=str(t / "claude"), XDG_CONFIG_HOME=str(t / "config"))

    def transcript(self, home, session, records):
        f = self.tmp / home / "projects" / "-p" / f"{session}.jsonl"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("".join(json.dumps(r) + "\n" for r in records))

    def run_improve(self, *args):
        return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True, env=self.env)

    def sessions(self, at):
        """Typed turns: three product (one an accepted suggestion, one in ~/.claude), two overhead; and a peer prompt,
        a WAKE, an injected-only prompt, a task notification, a cos notice, a tool result and a forked copy that
        must not count."""
        wt, dog, cosr = self.wt, self.dog, self.cosrepo
        s1 = [reply("m0", "Done: the export works.", wt, "feat-x", at),
              user("u1", "the export is wrong, use CSV <system-reminder>noise</system-reminder>", wt, "feat-x", at),
              reply("m1", "Fixed.", wt, "feat-x", at),
              user("u2", "yes, ship it", wt, "feat-x", at, promptSource="suggestion_accepted"),
              user("p1", "Another Claude session sent a message: hi", wt, "feat-x", at, kind="peer"),
              user("w1", "WAKE ci-failed · PR #3 @ abcdef0\ndo: fix", wt, "feat-x", at),
              user("i1", "<system-reminder>only injected</system-reminder>", wt, "feat-x", at),
              user("n1", "<task-notification>done</task-notification>", wt, "feat-x", at),
              user("c1", "cos: your PR merged", wt, "feat-x", at),
              {"type": "user", "uuid": "r1", "isSidechain": False, "cwd": wt, "gitBranch": "feat-x",
               "timestamp": iso(at), "origin": {"kind": "human"},
               "message": {"role": "user", "content": [{"type": "tool_result", "content": "x"}]}},
              user("u3", "what is on main?", dog, "main", at),
              reply("m2", "Nothing new.", cosr, "fix-y", at, out=1000),
              user("u4", "why did the test fail?", cosr, "fix-y", at)]
        self.transcript("claude", "s1", s1)
        self.transcript("claude", "s1-fork", s1[:2])  # a fork copies u1: counted once
        self.transcript("home/.claude", "s2", [user("u5", "add the badge", wt, "feat-x", at)])

    def test_metrics_counts_typed_turns_splits_product_and_joins_changes(self):
        self.sessions(LAST)
        before = monday(2) + timedelta(days=1)
        prs = [pr("Corgea/doghouse", 10, LAST, "COR-100: thing", "cor-100-thing", requested=2),
               pr("Corgea/doghouse", 11, LAST, "Other", "juan/other"),
               pr("Corgea/doghouse", 12, LAST + timedelta(hours=1), 'Revert "Other"', "revert-11",
                  "Reverts Corgea/doghouse#11"),
               pr("Corgea/doghouse", 13, before, "Part two", "juan/cor-100-part-two"),
               pr("Corgea/test-doghouse", 5, LAST, "Follow the export", "export",
                  "Corgea/doghouse#10 makes the export CSV."),
               pr("Corgea/test-doghouse", 6, LAST, "UTF-8 fix", "claude/dependabot-vanta-2026-11-18"),
               pr("Corgea/test-doghouse", 7, LAST, "UTF-8 tidy", "tidy")]
        (self.tmp / "prs.json").write_text(json.dumps(prs))
        done = self.run_improve("metrics")
        self.assertEqual(done.returncode, 0, done.stderr)
        out = self.tmp / "state" / "improve" / "metrics"
        self.assertEqual(sorted(p.name for p in out.iterdir()),
                         sorted(f"{week(monday(k))}.json" for k in (1, 2, 3, 4)))
        w = json.loads((out / f"{week(monday(1))}.json").read_text())
        self.assertEqual((w["product_turns"], w["overhead_turns"]), (3, 2))
        self.assertEqual(w["accepted_suggestions"], {"product": 1, "overhead": 0})
        # {10, 5 (links #10), 13 (shares COR-100, lands in the week its last PR merged)}, {11}, {12}, {6}, {7}
        self.assertEqual((w["merged_product_changes"], w["merged_product_prs"]), (5, 6))
        self.assertEqual(w["product_turns_per_change"], 0.6)
        self.assertEqual(w["guardrails"]["reverted_or_hotfixed"], {"prs": 1, "window_complete": False})
        self.assertEqual(w["guardrails"]["changes_requested_per_pr"], 0.33)
        self.assertEqual(w["guardrails"]["units"], {"product": 300.0, "overhead": 5100.0})
        # the span's older weeks have no transcripts, so no rolling ratio
        self.assertEqual(w["rolling_4w"], {"weeks": [week(monday(k)) for k in (4, 3, 2, 1)], "transcripts_full": False,
                                           "product_turns": 3, "merged_product_changes": 5,
                                           "product_turns_per_change": None})
        w2 = json.loads((out / f"{week(monday(2))}.json").read_text())
        self.assertEqual((w2["product_turns"], w2["merged_product_changes"], w2["merged_product_prs"]), (0, 0, 1))
        self.assertEqual((w["transcripts"], w2["transcripts"]), ("partial", "none"))
        self.assertIsNone(w2["product_turns_per_change"])
        calls = [c for c in map(json.loads, (self.tmp / "gh-calls").read_text().splitlines()) if c[:1] == ["api"]]
        self.assertEqual(len(calls), 4)  # doghouse's 4 PRs on two pages, test-doghouse's 3 on two
        self.assertIn("after=c1", calls[1])

    def test_product_list_from_config(self):
        self.sessions(LAST)
        (self.tmp / "config" / "cos").mkdir(parents=True)
        (self.tmp / "config" / "cos" / "improve.json").write_text(json.dumps({"product": ["0xjgv/cos"]}))
        done = self.run_improve("metrics", "--weeks", "1")
        self.assertEqual(done.returncode, 0, done.stderr)
        w = json.loads((self.tmp / "state" / "improve" / "metrics" / f"{week(monday(1))}.json").read_text())
        self.assertEqual((w["product_turns"], w["overhead_turns"]), (1, 4))
        self.assertIn("repo:0xjgv/cos ", (self.tmp / "gh-calls").read_text())

    def test_coverage_counts_transcripts_older_than_the_window(self):
        self.sessions(LAST)
        old = monday(9) + timedelta(days=1)  # before the 4 weeks a 1-week report reads
        self.transcript("claude", "s0", [reply("m9", "old", self.cosrepo, "fix-y", old)])
        done = self.run_improve("metrics", "--weeks", "1")
        self.assertEqual(done.returncode, 0, done.stderr)
        w = json.loads((self.tmp / "state" / "improve" / "metrics" / f"{week(monday(1))}.json").read_text())
        self.assertEqual((w["transcripts"], w["rolling_4w"]["transcripts_full"]), ("full", True))
        self.assertEqual(w["rolling_4w"]["product_turns"], 3)

    def lesson(self):
        d = self.tmp / "state" / "cos-x"
        d.mkdir(parents=True)
        events = [{"v": 3, "seq": 1, "at": iso(NOW), "kind": "say", "task": "t1", "text": "lesson: ran tests late"},
                  {"v": 3, "seq": 2, "at": iso(NOW), "kind": "say", "task": "t1", "text": "a note"}]
        (d / "events.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events))

    def claude_calls(self):
        p = self.tmp / "claude-calls"
        return [json.loads(x) for x in p.read_text().splitlines()] if p.exists() else []

    def test_mine_labels_caches_and_reports(self):
        self.sessions(NOW)
        self.lesson()
        done = self.run_improve("mine", "--batch", "2")
        self.assertEqual(done.returncode, 0, done.stderr)
        calls = self.claude_calls()
        # doghouse's 4 turns in two batches, cos's 1, the lesson's 1
        self.assertEqual(len(calls), 4)
        self.assertEqual(calls[0][calls[0].index("--model") + 1], "claude-sonnet-5-5")
        self.assertEqual(calls[0][calls[0].index("--tools") + 1], "")
        self.assertIn("--no-session-persistence", calls[0])
        prompts = [x for x in (self.tmp / "claude-stdin").read_text().split("\0") if x]
        self.assertIn('"prev": "Done: the export works."', prompts[0])
        self.assertNotIn("noise", prompts[0])
        lines = (self.tmp / "state" / "improve" / "turns.jsonl").read_text().splitlines()
        rows = {r["id"]: r for r in map(json.loads, lines)}
        self.assertEqual(sorted(rows), ["u1", "u2", "u3", "u4", "u5"])
        self.assertEqual(rows["u1"]["type"], "correction")
        self.assertEqual(rows["u1"]["correction"]["theme"], "Misread intent or requirement")
        self.assertTrue(rows["u2"]["accepted_suggestion"])
        self.assertEqual((rows["u1"]["product"], rows["u3"]["product"]), (True, False))
        self.assertIn("labeled now 5, cached 0, unlabeled 0", done.stdout)
        self.assertIn("types: new-task 0, question 4, approval 0, correction 1, other 0", done.stdout)
        self.assertIn("correction themes: Misread intent or requirement 1", done.stdout)
        self.assertIn("ledger lessons 1: labeled now 1", done.stdout)
        self.assertIn("cost $0.40 of $5.00 cap", done.stdout)
        again = self.run_improve("mine", "--batch", "2")
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertIn("labeled now 0, cached 5", again.stdout)
        self.assertIn("cost $0.00", again.stdout)
        self.assertEqual(len(self.claude_calls()), 4)

    def test_mine_stops_at_the_budget_cap(self):
        self.sessions(NOW)
        done = self.run_improve("mine", "--batch", "1", "--max-budget-usd", "0.15")
        self.assertEqual(done.returncode, 0, done.stderr)
        calls = self.claude_calls()
        self.assertEqual([c[c.index("--max-budget-usd") + 1] for c in calls], ["0.15", "0.05"])
        self.assertIn("labeled now 2, cached 0, unlabeled 3 (3 left by the budget cap)", done.stdout)
        self.assertIn("cost $0.20 of $0.15 cap", done.stdout)

    def test_mine_leaves_a_failed_batch_unlabeled(self):
        self.sessions(NOW)
        (self.tmp / "claude-garbage").touch()
        done = self.run_improve("mine")
        self.assertEqual(done.returncode, 1)
        self.assertIn("unlabeled", done.stderr)
        self.assertIn("labeled now 0, cached 0, unlabeled 5", done.stdout)

    def test_sample_and_score(self):
        state = self.tmp / "state" / "improve"
        state.mkdir(parents=True)
        rows = [{"id": f"c{i}", "at": "x", "repo": "r", "prev": "", "text": "t", "type": "correction"}
                for i in range(60)] + [{"id": f"o{i}", "at": "x", "repo": "r", "prev": "", "text": "t",
                                        "type": "question"} for i in range(200)]
        (state / "turns.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
        done = self.run_improve("sample", "--seed", "1")
        self.assertEqual(done.returncode, 0, done.stderr)
        path = next(state.glob("sample-*.jsonl"))
        got = [json.loads(x) for x in path.read_text().splitlines()]
        flagged = [r for r in got if r["stratum"] == "flagged"]
        rest = [r for r in got if r["stratum"] == "unflagged"]
        self.assertEqual((len(flagged), len(rest)), (50, 50))
        self.assertTrue(all(r["miner_type"] == "correction" and r["stratum_size"] == 60 for r in flagged))
        self.assertTrue(all(r["miner_type"] != "correction" and r["stratum_size"] == 200 for r in rest))
        self.assertTrue(all(r["label"] is None for r in got))
        empty = self.run_improve("score", str(path))
        self.assertEqual(empty.returncode, 1)
        again = self.run_improve("sample")  # never over a file that may hold labels
        self.assertEqual(again.returncode, 1)
        self.assertIn("exists", again.stderr)
        for r in flagged:
            r["label"] = "correction"
        path.write_text("".join(json.dumps(r) + "\n" for r in flagged + rest))
        half = self.run_improve("score", str(path))
        self.assertIn("labeled 50 of 100", half.stdout)
        self.assertIn("recall None weighted", half.stdout)
        self.assertIn("every row labeled) incomplete", half.stdout)
        for r in flagged + rest:
            r["label"] = None
        flagged[0]["label"], rest[0]["label"] = "correction", "question"
        path.write_text("".join(json.dumps(r) + "\n" for r in flagged + rest))
        two = self.run_improve("score", str(path))  # perfect on 2 rows is no pass
        self.assertIn("precision 1.0", two.stdout)
        self.assertIn("recall 1.0", two.stdout)
        self.assertIn("every row labeled) incomplete", two.stdout)
        for i, r in enumerate(flagged):
            r["label"] = "correction" if i < 40 else "other"
        for i, r in enumerate(rest):
            r["label"] = "correction" if i < 5 else "question"
        path.write_text("".join(json.dumps(r) + "\n" for r in flagged + rest))
        done = self.run_improve("score", str(path))
        self.assertEqual(done.returncode, 0, done.stderr)
        # precision 40/50; recall weights each stratum by its size: 40*60/50 = 48 found, 5*200/50 = 20 missed
        self.assertIn("precision 0.8 (40/50", done.stdout)
        self.assertIn("recall 0.706 weighted (raw 40/45", done.stdout)
        self.assertIn("labeled 100 of 100", done.stdout)
        self.assertIn("every row labeled) fail", done.stdout)

    def test_bad_config_and_gh_reply(self):
        (self.tmp / "config" / "cos").mkdir(parents=True)
        cfg = self.tmp / "config" / "cos" / "improve.json"
        cfg.write_text('{"product": ["Corgea/doghouse",]}')
        done = self.run_improve("metrics")
        self.assertEqual(done.returncode, 1)
        self.assertIn("improve.json", done.stderr)
        cfg.write_text('{"product": ["Corgea/doghouse"]}')
        (self.tmp / "prs.json").write_text('"not a list"')
        done = self.run_improve("metrics")
        self.assertEqual(done.returncode, 1)
        self.assertIn("gh search of Corgea/doghouse", done.stderr)

    def test_bad_usage(self):
        for args in ([], ["nope"], ["metrics", "--weeks"], ["mine", "--days", "x"], ["mine", "--bogus", "1"],
                     ["mine", "--batch", "0"], ["score"], ["sample", "--seed", "1", "--seed", "2"]):
            done = self.run_improve(*args)
            self.assertEqual(done.returncode, 2, (args, done.stderr))
            self.assertIn("usage:", done.stderr)


if __name__ == "__main__":
    unittest.main()
