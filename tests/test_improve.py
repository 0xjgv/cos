"""Covers `cos improve` (cos/bin/improve.py) on synthetic transcripts in temp config homes, a stub gh and a stub
claude: the typed-turn rule, the product and overhead split, the change join and guardrails in metrics, the miner's
cache, budget cap and failures, the sample's strata and the score's precision and weighted recall; and decisions'
classes, rows, weekly report, holdout and shadow guesses on ledgers in a temp state root."""
import fcntl
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock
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


def git_repo(d, origin, default=None):
    """A git repository at d whose origin is the GitHub repo `origin`, its origin/HEAD at `default` when given."""
    d.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "-C", str(d), "init", "-q"], check=True)
    subprocess.run(["git", "-C", str(d), "remote", "add", "origin", f"https://github.com/{origin}.git"], check=True)
    if default:
        subprocess.run(["git", "-C", str(d), "symbolic-ref", "refs/remotes/origin/HEAD",
                        f"refs/remotes/origin/{default}"], check=True)
    return str(d)


def pr(repo, n, merged, title="t", branch="b", body="", requested=()):
    return {"url": f"https://github.com/{repo}/pull/{n}", "number": n, "title": title, "body": body,
            "headRefName": branch, "mergedAt": merged.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "repository": {"nameWithOwner": repo}, "reviews": {"nodes": [{"commit": {"oid": c}} for c in requested]}}


class Improve(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        t = self.tmp
        git_repo(t / "code" / "doghouse", "Corgea/doghouse")
        git_repo(t / "code" / "cos", "0xjgv/cos")
        self.dog = str(t / "code" / "doghouse")
        subprocess.run(["git", "-C", self.dog, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q",
                        "--allow-empty", "-m", "init"], check=True)
        subprocess.run(["git", "-C", self.dog, "worktree", "add", "-q", ".worktrees/feat-x", "-b", "feat-x"],
                       check=True)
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
    if os.path.exists({str(t / 'claude-novel')!r}) and "wrong" in x["text"]:
        out.append({{"id": x["id"], "type": "correction", "did": "d", "wanted": "w", "rule": "none",
                    "theme": "Acme customer table\\nsecond line", "replay": "r"}})
    elif os.path.exists({str(t / 'claude-thin')!r}):
        out.append({{"id": [x["id"]], "type": "question"}})  # an id that is no string
        out.append({{"id": x["id"], "type": "question" if x["text"].startswith("lesson:") else
                    "correction" if "wrong" in x["text"] else "question"}})
    elif "wrong" in x["text"] or x["text"].startswith("lesson:"):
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
        self.transcript("home/.claude-work", "s3", [user("u6", "add the icon", wt, "feat-x", at)])
        (self.tmp / "home/.claude-work/.claude.json").write_text("{}")

    def test_metrics_counts_typed_turns_splits_product_and_joins_changes(self):
        self.sessions(LAST)
        before = monday(2) + timedelta(days=1)
        # two reviews requesting changes on one commit and one on the next: 2 rounds
        prs = [pr("Corgea/doghouse", 10, LAST, "COR-100: thing", "cor-100-thing", requested=("a1", "a1", "b2"),
                  body="[COR-100](https://linear.app/corgea/issue/COR-100)"),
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
        self.assertEqual(sorted(p.name for p in out.glob("*-W*.json")),
                         sorted(f"{week(monday(k))}.json" for k in (1, 2, 3, 4)))
        w = json.loads((out / f"{week(monday(1))}.json").read_text())
        self.assertEqual((w["product_turns"], w["overhead_turns"]), (4, 2))
        self.assertEqual(w["unreadable_transcripts"], 0)
        self.assertEqual(w["accepted_suggestions"], {"product": 1, "overhead": 0})
        # {10, 5 (links #10), 13 (shares COR-100, lands in the week its last PR merged)}, {11}, {12}, {6}, {7}
        self.assertEqual((w["merged_product_changes"], w["merged_product_prs"]), (5, 6))
        self.assertEqual(w["product_turns_per_change"], 0.8)
        self.assertEqual(w["guardrails"]["reverted_or_hotfixed"], {"prs": 1, "window_complete": False})
        self.assertEqual(w["guardrails"]["change_request_rounds_per_pr"], 0.33)
        self.assertEqual(w["guardrails"]["units"], {"product": 300.0, "overhead": 5100.0})
        # the span's older weeks have no transcripts, so no rolling ratio
        self.assertEqual(w["rolling_4w"], {"weeks": [week(monday(k)) for k in (4, 3, 2, 1)], "transcripts_full": False,
                                           "product_turns": 4, "merged_product_changes": 5,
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
        self.assertEqual((w["product_turns"], w["overhead_turns"]), (1, 5))
        self.assertIn("repo:0xjgv/cos ", (self.tmp / "gh-calls").read_text())

    def keep(self, days):
        for home in ("claude", "home/.claude", "home/.claude-work"):
            (self.tmp / home).mkdir(parents=True, exist_ok=True)
            (self.tmp / home / "settings.json").write_text(json.dumps({"cleanupPeriodDays": days}))

    def test_coverage_stops_at_the_retention_period(self):
        self.sessions(LAST)
        old = monday(9) + timedelta(days=1)
        self.transcript("claude", "s0", [reply("m9", "old", self.cosrepo, "fix-y", old)])
        self.keep(14)  # covers last week on any weekday, not the 4 weeks before it
        done = self.run_improve("metrics", "--weeks", "1")
        self.assertEqual(done.returncode, 0, done.stderr)
        w = json.loads((self.tmp / "state" / "improve" / "metrics" / f"{week(monday(1))}.json").read_text())
        self.assertEqual((w["transcripts"], w["rolling_4w"]["transcripts_full"]), ("full", False))
        self.assertIsNone(w["rolling_4w"]["product_turns_per_change"])

    def test_a_rerun_keeps_a_week_measured_whole(self):
        self.sessions(LAST)
        self.keep(365)
        old = monday(9) + timedelta(days=1)
        self.transcript("claude", "s0", [reply("m9", "old", self.cosrepo, "fix-y", old)])
        self.assertEqual(self.run_improve("metrics", "--weeks", "1").returncode, 0)
        f = self.tmp / "state" / "improve" / "metrics" / f"{week(monday(1))}.json"
        first = json.loads(f.read_text())
        self.assertEqual((first["transcripts"], first["product_turns"]), ("full", 4))
        for name in ("s0", "s1", "s1-fork"):  # Claude Code deleted these sessions since
            (self.tmp / "claude" / "projects" / "-p" / f"{name}.jsonl").unlink()
        self.assertEqual(self.run_improve("metrics", "--weeks", "1").returncode, 0)
        again = json.loads(f.read_text())
        self.assertEqual((again["transcripts"], again["product_turns"], again["overhead_turns"]), ("full", 4, 2))
        self.assertEqual(again["guardrails"]["units"], first["guardrails"]["units"])

    def test_a_rerun_that_reads_a_new_transcript_home_measures_the_week_again(self):
        self.sessions(LAST)
        self.keep(365)
        old = monday(9) + timedelta(days=1)
        self.transcript("claude", "s0", [reply("m9", "old", self.cosrepo, "fix-y", old)])
        self.assertEqual(self.run_improve("metrics", "--weeks", "1").returncode, 0)
        f = self.tmp / "state" / "improve" / "metrics" / f"{week(monday(1))}.json"
        self.assertEqual(json.loads(f.read_text())["product_turns"], 4)
        orca = "home/.orca/claude-profiles/p1/home"  # an Orca profile home that keeps transcripts for less time
        self.transcript(orca, "s7", [user("u9", "add a chart", self.wt, "feat-x", LAST)])
        (self.tmp / orca / "settings.json").write_text(json.dumps({"cleanupPeriodDays": 1}))
        self.assertEqual(self.run_improve("metrics", "--weeks", "1").returncode, 0)
        again = json.loads(f.read_text())
        self.assertEqual((again["transcripts"] == "full", again["product_turns"]), (False, 5))

    def test_a_rerun_that_reads_the_same_transcripts_by_another_home_keeps_the_week(self):
        self.sessions(LAST)
        self.keep(365)
        old = monday(9) + timedelta(days=1)
        self.transcript("claude", "s0", [reply("m9", "old", self.cosrepo, "fix-y", old)])
        self.assertEqual(self.run_improve("metrics", "--weeks", "1").returncode, 0)
        orca = self.tmp / "home/.orca/claude-profiles/p1/home"  # its projects/ links to one already read
        orca.mkdir(parents=True)
        (orca / "projects").symlink_to(self.tmp / "claude" / "projects")
        (orca / "settings.json").write_text(json.dumps({"cleanupPeriodDays": 1}))
        self.assertEqual(self.run_improve("metrics", "--weeks", "1").returncode, 0)
        again = json.loads((self.tmp / "state" / "improve" / "metrics" / f"{week(monday(1))}.json").read_text())
        self.assertEqual((again["transcripts"], again["product_turns"]), ("full", 4))

    def test_a_rerun_keeps_every_week_of_a_rolling_total(self):
        self.sessions(LAST)
        self.keep(365)
        old = monday(9) + timedelta(days=1)
        self.transcript("claude", "s0", [reply("m9", "old", self.cosrepo, "fix-y", old)])
        earlier = monday(3) + timedelta(days=2)  # a week inside the rolling span, not the reported one
        self.transcript("claude", "s6", [user("u8", "add a filter", self.wt, "feat-x", earlier),
                                         reply("m8", "added", self.wt, "feat-x", earlier, out=100)])
        self.assertEqual(self.run_improve("metrics", "--weeks", "1").returncode, 0)
        f = self.tmp / "state" / "improve" / "metrics" / f"{week(monday(1))}.json"
        first = json.loads(f.read_text())
        self.assertEqual((first["rolling_4w"]["transcripts_full"], first["rolling_4w"]["product_turns"]), (True, 5))
        for name in ("s0", "s6"):  # Claude Code deleted the earlier weeks' sessions since
            (self.tmp / "claude" / "projects" / "-p" / f"{name}.jsonl").unlink()
        self.assertEqual(self.run_improve("metrics", "--weeks", "1").returncode, 0)
        self.assertEqual(json.loads(f.read_text())["rolling_4w"], first["rolling_4w"])

    def test_a_turn_before_its_reply_counts_for_coverage(self):
        self.keep(365)
        sunday = monday(1) - timedelta(hours=1)
        self.transcript("claude", "s5", [user("u7", "fix it", self.wt, "feat-x", sunday),
                                         reply("m7", "on it", self.wt, "feat-x", monday(1) + timedelta(hours=1))])
        self.assertEqual(self.run_improve("metrics", "--weeks", "2").returncode, 0)
        w = json.loads((self.tmp / "state" / "improve" / "metrics" / f"{week(monday(2))}.json").read_text())
        self.assertEqual((w["transcripts"], w["product_turns"]), ("partial", 1))

    def test_coverage_counts_transcripts_older_than_the_window(self):
        self.sessions(LAST)
        self.keep(365)
        old = monday(9) + timedelta(days=1)  # before the 4 weeks a 1-week report reads
        self.transcript("claude", "s0", [reply("m9", "old", self.cosrepo, "fix-y", old)])
        f = self.tmp / "claude" / "projects" / "-p" / "s0.jsonl"
        os.utime(f, (old.timestamp(), old.timestamp()))  # untouched since, so no read picks it up
        done = self.run_improve("metrics", "--weeks", "1")
        self.assertEqual(done.returncode, 0, done.stderr)
        w = json.loads((self.tmp / "state" / "improve" / "metrics" / f"{week(monday(1))}.json").read_text())
        self.assertEqual((w["transcripts"], w["rolling_4w"]["transcripts_full"]), ("full", True))
        self.assertEqual(w["rolling_4w"]["product_turns"], 4)
        two = self.run_improve("metrics", "--weeks", "2")
        self.assertEqual(two.returncode, 0, two.stderr)
        again = json.loads((self.tmp / "state" / "improve" / "metrics" / f"{week(monday(1))}.json").read_text())
        self.assertEqual(again["rolling_4w"], w["rolling_4w"])

    def test_product_is_the_origin_repo_off_its_default_branch(self):
        t = self.tmp
        fork = git_repo(t / "code" / "fork" / "doghouse", "someone/doghouse")
        renamed = git_repo(t / "code" / "dh", "Corgea/doghouse")
        trunk = git_repo(t / "code" / "tr", "Corgea/doghouse", default="trunk")
        self.transcript("claude", "s9", [user("f1", "a", fork, "feat", LAST), user("r1", "b", renamed, "feat", LAST),
                                         user("t1", "c", trunk, "trunk", LAST), user("t2", "d", trunk, "main", LAST),
                                         user("t3", "e", trunk, "feat", LAST),
                                         user("d1", "f", self.dog + "/.worktrees/gone-branch", "HEAD", LAST)])
        done = self.run_improve("metrics", "--weeks", "1")
        self.assertEqual(done.returncode, 0, done.stderr)
        w = json.loads((t / "state" / "improve" / "metrics" / f"{week(monday(1))}.json").read_text())
        # the fork, trunk and a detached HEAD overhead; the renamed checkout, main in a trunk repo and a feature
        # branch product
        self.assertEqual((w["product_turns"], w["overhead_turns"]), (3, 3))

    def test_unreadable_transcript_is_reported(self):
        self.sessions(LAST)
        f = self.tmp / "claude" / "projects" / "-p" / "s1-fork.jsonl"
        f.chmod(0)
        self.addCleanup(f.chmod, 0o644)
        done = self.run_improve("metrics", "--weeks", "1")
        self.assertEqual(done.returncode, 1)
        self.assertIn("1 transcripts could not be read", done.stderr)
        w = json.loads((self.tmp / "state" / "improve" / "metrics" / f"{week(monday(1))}.json").read_text())
        self.assertEqual(w["unreadable_transcripts"], 1)
        self.assertEqual(w["transcripts"], "incomplete")

    def test_output_ignores_ledger_dir_and_is_private(self):
        self.sessions(NOW)
        repo_ledger = self.tmp / "code" / "cos" / "ledger"
        repo_ledger.mkdir()
        self.lesson()  # under the state root, read though LEDGER_DIR names another ledger
        self.env["LEDGER_DIR"] = str(repo_ledger)
        os.chmod(self.tmp, 0o755)
        done = subprocess.run(["sh", "-c", f"umask 022; exec {sys.executable} {SCRIPT} mine"], capture_output=True,
                              text=True, env=self.env)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertFalse((self.tmp / "code" / "cos" / "improve").exists())
        self.assertIn("ledger lessons 1:", done.stdout)
        d = self.tmp / "state" / "improve"
        self.assertEqual(stat.S_IMODE(d.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE((d / "turns.jsonl").stat().st_mode), 0o600)
        self.write_turns(60, 200)
        self.assertEqual(self.run_improve("sample").returncode, 0)
        self.assertEqual({stat.S_IMODE(p.stat().st_mode) for p in d.glob("sample-*.jsonl")}, {0o600})

    def test_a_second_miner_waits_for_none(self):
        self.sessions(NOW)
        d = self.tmp / "state" / "improve"
        d.mkdir(parents=True)
        with open(d / "mine.lock", "a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            done = self.run_improve("mine")
        self.assertEqual(done.returncode, 1)
        self.assertIn("another cos improve mine is running", done.stderr)
        self.assertEqual(self.claude_calls(), [])

    def test_rules_and_citations(self):
        sys.path.insert(0, str(SCRIPT.parent))
        self.addCleanup(sys.path.remove, str(SCRIPT.parent))
        import improve
        outside = self.tmp / "secret.txt"
        outside.write_text("SECRET\n")
        (Path(self.cosrepo) / "AGENTS.md").symlink_to(outside)
        (Path(self.cosrepo) / "CLAUDE.md").write_text("one\ntwo\n")
        os.environ["HOME"], home = str(self.tmp / "home"), os.environ["HOME"]
        os.environ["CLAUDE_CONFIG_DIR"], ccd = str(self.tmp / "claude"), os.environ.get("CLAUDE_CONFIG_DIR")
        try:
            text, shown = improve.rules(self.cosrepo)
        finally:
            os.environ["HOME"] = home
            if ccd is None:
                del os.environ["CLAUDE_CONFIG_DIR"]
            else:
                os.environ["CLAUDE_CONFIG_DIR"] = ccd
        self.assertNotIn("SECRET", text)  # a symlink out of the repository is not read
        name = next(k for k in shown if k.endswith("cos/CLAUDE.md"))
        self.assertEqual(shown[name], 2)
        corr = {"type": "correction", "did": "d", "wanted": "w", "theme": "t", "replay": "r"}
        for rule, ok in (("none", True), (f"{name}:2", True), (f"{name}:1-2", True), (f"{name}:0", False),
                         (f"{name}:3", False), ("other.md:1", False), ("", False)):
            self.assertEqual(improve.valid(dict(corr, rule=rule), False, shown), ok, rule)

    def test_kickoff_and_revive_are_not_turns(self):
        brief = self.tmp / "brief.md"
        brief.write_text("# Do the thing\n\nBuild it.\n")
        d = self.tmp / "state" / "cos-x"
        d.mkdir(parents=True)
        recovery = self.tmp / "recovery.md"
        recovery.write_text("Pick up where the last lead stopped.\n")
        events = [{"v": 3, "seq": 1, "at": iso(LAST), "kind": "set", "task": "l1",
                   "fields": {"lead_conversation": "claude-code:lead1", "brief": str(brief)}},
                  {"v": 3, "seq": 2, "at": iso(LAST), "kind": "set", "task": "l1",
                   "fields": {"lead_conversation": "claude-code:lead2", "brief": str(recovery)}}]
        (d / "events.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events))
        sys.path.insert(0, str(SCRIPT.parent))
        self.addCleanup(sys.path.remove, str(SCRIPT.parent))
        import revive
        c = self.cosrepo
        # a fork read first holds the kickoff under its own conversation; the recovery brief went to lead2
        self.transcript("claude", "afork", [user("k1", "# Do the thing\n\nBuild it.", c, "fix-y", LAST)])
        self.transcript("claude", "lead2", [user("k2", "Pick up where the last lead stopped.", c, "fix-y", LAST)])
        self.transcript("claude", "lead1", [user("k1", "# Do the thing\n\nBuild it.", c, "fix-y", LAST),
                                            user("v1", revive.TEXT, c, "fix-y", LAST),
                                            user("v2", revive.BOOT_TEXT, c, "fix-y", LAST),
                                            user("h1", "also handle the empty case", c, "fix-y", LAST)])
        done = self.run_improve("metrics", "--weeks", "1")
        self.assertEqual(done.returncode, 0, done.stderr)
        w = json.loads((self.tmp / "state" / "improve" / "metrics" / f"{week(monday(1))}.json").read_text())
        self.assertEqual(w["overhead_turns"], 1)

    def test_join_rules(self):
        sys.path.insert(0, str(SCRIPT.parent))
        self.addCleanup(sys.path.remove, str(SCRIPT.parent))
        import improve

        def p(repo, n, title="t", branch="b", body="", at=0):
            return {"url": f"https://github.com/{repo}/pull/{n}", "repo": repo.lower(), "number": n, "title": title,
                    "body": body, "branch": branch, "merged_at": at, "rounds": 0}
        prs = [p("O/a", 1, "CVE-2026-41234: bump"), p("O/a", 2, "CVE-2026-55555: bump"),
               p("O/a", 3, "COR-42: one"), p("O/b", 4, "COR-42: two"), p("O/a", 8, "UTF-8 fix"),
               p("O/a", 9, "UTF-8 tidy", body="https://linear.app/o/issue/COR-1"),
               p("O/a", 5, branch="vanta-2026-11-18"), p("O/a", 6, branch="vanta-2026-12-01"),
               p("O/b", 7, 'Revert "x"', body="Reverts https://github.com/O/a/pull/5", at=3600),
               p("O/b", 10, body="needs O/a#20"), p("O/b", 11, body="needs O/a#20"), p("O/a", 20),
               p("O/b", 12, body="Follows O/a#21"), p("O/a", 21),
               p("O/a", 30, "COR-77: ship"), p("O/a", 31, 'Revert "COR-77: ship"', branch="cor-77-revert"),
               p("O/b", 32, body="Needs O/a#33 and O/a#99"), p("O/a", 33),
               p("O/b", 34, body="Follows O/a#35"), p("O/a", 35, 'Revert "y"')]
        got, ambiguous = improve.changes(prs, {"COR"})
        groups = sorted(sorted(x["number"] for x in g) for g in got)
        # distinct CVEs and dated branches apart, a short ticket together, a revert joining nothing (by link or
        # ticket), a shared prerequisite joining neither PR that names it, a one-to-one companion joined, a PR naming
        # two targets (one outside the search) joining neither
        self.assertEqual(groups, [[1], [2], [3, 4], [5], [6], [7], [8], [9], [10], [11], [12, 21], [20], [30], [31],
                                  [32], [33], [34], [35]])
        self.assertEqual(ambiguous, 4)  # 10, 11, 32, and 34, whose one link names a revert
        cfg = self.tmp / "config" / "cos"
        cfg.mkdir(parents=True)
        (cfg / "improve.json").write_text(json.dumps({"product": ["O/a"], "tickets": ["cor"]}))
        with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(self.tmp / "config")}):
            self.assertEqual(improve.config(), (["O/a"], ["COR"]))  # a lowercase prefix still joins
        self.assertEqual(improve.broken(prs), {"https://github.com/O/a/pull/5"})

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
        # doghouse's 5 turns in three batches, cos's 1, the lesson's 1
        self.assertEqual(len(calls), 5)
        self.assertEqual(calls[0][calls[0].index("--model") + 1], "claude-sonnet-5-5")
        self.assertEqual(calls[0][calls[0].index("--tools") + 1], "")
        self.assertIn("--no-session-persistence", calls[0])
        self.assertEqual(calls[0][calls[0].index("--setting-sources") + 1], "project,local")  # no user hooks
        prompts = [x for x in (self.tmp / "claude-stdin").read_text().split("\0") if x]
        self.assertIn('"prev": "Done: the export works."', prompts[0])
        self.assertNotIn("noise", prompts[0])
        lines = (self.tmp / "state" / "improve" / "turns.jsonl").read_text().splitlines()
        rows = {r["id"]: r for r in map(json.loads, lines)}
        self.assertEqual(sorted(rows), ["u1", "u2", "u3", "u4", "u5", "u6"])
        self.assertEqual(rows["u1"]["type"], "correction")
        self.assertEqual(rows["u1"]["correction"]["theme"], "Misread intent or requirement")
        self.assertTrue(rows["u2"]["accepted_suggestion"])
        self.assertEqual((rows["u1"]["product"], rows["u3"]["product"]), (True, False))
        self.assertIn("labeled now 6, cached 0, unlabeled 0", done.stdout)
        whole = self.run_improve("mine", "--days", "1")  # nothing new: no call
        self.assertEqual(len(self.claude_calls()), 5, whole.stdout)
        self.assertIn("types: new-task 0, question 5, approval 0, correction 1, other 0", done.stdout)
        self.assertIn("correction themes: Misread intent or requirement 1", done.stdout)
        self.assertIn("ledger lessons 1: labeled now 1", done.stdout)
        self.assertIn("cost $0.50 of $5.00 cap", done.stdout)
        again = self.run_improve("mine", "--batch", "2")
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertIn("labeled now 0, cached 6", again.stdout)
        self.assertIn("cost $0.00", again.stdout)
        self.assertEqual(len(self.claude_calls()), 5)

    def test_mine_shows_each_checkout_its_own_rules(self):
        self.sessions(NOW)
        Path(self.wt, "AGENTS.md").write_text("branch rule\n")
        done = self.run_improve("mine")
        self.assertEqual(done.returncode, 0, done.stderr)
        prompts = [x for x in (self.tmp / "claude-stdin").read_text().split("\0") if x]
        self.assertEqual(len(prompts), 3)  # the worktree, the main checkout, cos
        with_rule = [p for p in prompts if "branch rule" in p]
        self.assertEqual(len(with_rule), 1)
        self.assertIn("the export is wrong", with_rule[0])
        self.assertNotIn("what is on main?", with_rule[0])

    def test_new_themes_are_counted_not_printed(self):
        self.sessions(NOW)
        (self.tmp / "claude-novel").touch()
        done = self.run_improve("mine")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertNotIn("customer", done.stdout)
        self.assertIn("new themes 1 (1 distinct)", done.stdout)

    def test_mine_stops_at_the_budget_cap(self):
        self.sessions(NOW)
        done = self.run_improve("mine", "--batch", "1", "--max-budget-usd", "0.156")
        self.assertEqual(done.returncode, 1, done.stderr)  # it ran over the cap
        calls = self.claude_calls()
        self.assertEqual([c[c.index("--max-budget-usd") + 1] for c in calls], ["0.15", "0.05"])  # rounded down
        self.assertIn("labeled now 2, cached 0, unlabeled 4 (4 left by the budget cap)", done.stdout)
        self.assertIn("cost $0.20 of $0.16 cap; over the cap", done.stdout)

    def test_mine_leaves_a_failed_batch_unlabeled(self):
        self.sessions(NOW)
        (self.tmp / "claude-garbage").touch()
        done = self.run_improve("mine")
        self.assertEqual(done.returncode, 1)
        self.assertIn("reported no cost", done.stderr)
        self.assertEqual(len(self.claude_calls()), 1)  # an unknown cost stops the run
        self.assertIn("labeled now 0, cached 0, unlabeled 6", done.stdout)
        self.assertIn("1 call of unknown cost", done.stdout)

    def test_mine_caches_only_complete_labels(self):
        self.sessions(NOW)
        self.lesson()
        (self.tmp / "claude-thin").touch()
        done = self.run_improve("mine")
        self.assertEqual(done.returncode, 1)
        rows = [json.loads(x) for x in (self.tmp / "state" / "improve" / "turns.jsonl").read_text().splitlines()]
        self.assertNotIn("u1", [r["id"] for r in rows])  # a correction with no fields stays unlabeled
        self.assertEqual(len(rows), 5)
        self.assertFalse((self.tmp / "state" / "improve" / "lessons.jsonl").exists())  # a lesson as a question

    def write_turns(self, corrections, others):
        state = self.tmp / "state" / "improve"
        state.mkdir(parents=True, exist_ok=True)
        rows = [{"id": f"c{i}", "at": "x", "repo": "r", "prev": "p", "text": "t", "type": "correction"}
                for i in range(corrections)] + [{"id": f"o{i}", "at": "x", "repo": "r", "prev": "p", "text": "t",
                                                 "type": "question"} for i in range(others)]
        (state / "turns.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
        return state

    def test_sample_needs_50_of_each(self):
        state = self.write_turns(50, 200)
        rows = [json.loads(x) for x in (state / "turns.jsonl").read_text().splitlines()]
        rows[0]["text"] = "# Brief\n\nDo it."  # a cached kickoff is no turn to sample
        rows[0]["conv"] = "claude-code:lead1"
        (state / "turns.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
        (self.tmp / "brief.md").write_text("# Brief\n\nDo it.\n")
        (self.tmp / "state" / "cos-x").mkdir(parents=True)
        (self.tmp / "state" / "cos-x" / "events.jsonl").write_text(json.dumps(
            {"v": 3, "seq": 1, "at": iso(LAST), "kind": "set", "task": "l1",
             "fields": {"lead_conversation": "claude-code:lead1", "brief": str(self.tmp / "brief.md")}}) + "\n")
        done = self.run_improve("sample")
        self.assertEqual(done.returncode, 1)
        self.assertIn("49 flagged and 200 unflagged, 50 of each needed", done.stderr)
        self.assertEqual(list(state.glob("sample-*")), [])

    def test_sample_and_score(self):
        state = self.write_turns(60, 200)
        done = self.run_improve("sample", "--seed", "1")
        self.assertEqual(done.returncode, 0, done.stderr)
        path = next(p for p in state.glob("sample-*.jsonl") if not p.name.endswith(".key.jsonl"))
        key = {k["id"]: k for k in map(json.loads, Path(str(path)[:-6] + ".key.jsonl").read_text().splitlines())}
        got = [json.loads(x) for x in path.read_text().splitlines()]
        self.assertEqual(set(got[0]), {"id", "prev", "text", "label"})  # blind: no miner answer, no stratum
        strata = [key[r["id"]]["stratum"] for r in got]
        self.assertEqual((strata.count("flagged"), strata.count("unflagged")), (50, 50))
        self.assertNotEqual(strata[:50], ["flagged"] * 50)  # shuffled
        self.assertTrue(all(k["stratum_size"] == (60 if k["stratum"] == "flagged" else 200) for k in key.values()))
        self.assertTrue(all(r["label"] is None for r in got))
        empty = self.run_improve("score", str(path))
        self.assertEqual(empty.returncode, 1)
        again = self.run_improve("sample")  # never over a file that may hold labels
        self.assertEqual(again.returncode, 1)
        self.assertIn("exists", again.stderr)
        moved = path.with_name("moved.jsonl")
        path.rename(moved)  # moving only the labels aside leaves the key, which a new sample must not touch
        keybytes = Path(str(path)[:-6] + ".key.jsonl").read_bytes()
        third = self.run_improve("sample", "--seed", "2")
        self.assertEqual(third.returncode, 1)
        self.assertEqual(Path(str(path)[:-6] + ".key.jsonl").read_bytes(), keybytes)
        self.assertFalse(path.exists())
        moved.rename(path)
        flagged = [r for r in got if key[r["id"]]["stratum"] == "flagged"]
        rest = [r for r in got if key[r["id"]]["stratum"] == "unflagged"]

        def save(newline=True):
            path.write_text("\n".join(json.dumps(r) for r in got) + ("\n" if newline else ""))
        for r in flagged:
            r["label"] = "correction"
        save()
        half = self.run_improve("score", str(path))
        self.assertIn("labeled 50 of 100", half.stdout)
        self.assertIn("recall None weighted", half.stdout)
        self.assertIn("provisional (labeled flagged 50/50, unflagged 0/50)", half.stdout)
        for r in got:
            r["label"] = None
        flagged[0]["label"], rest[0]["label"] = "correction", "question"
        save()
        two = self.run_improve("score", str(path))  # perfect on 2 rows is no pass
        self.assertIn("precision 1.0", two.stdout)
        self.assertIn("recall 1.0", two.stdout)
        self.assertIn("provisional (labeled flagged 1/50, unflagged 1/50)", two.stdout)
        for i, r in enumerate(flagged):
            r["label"] = "correction" if i < 40 else "other"
        for i, r in enumerate(rest):
            r["label"] = "correction" if i < 5 else "question"
        save(newline=False)  # a hand-saved file may end without a newline
        done = self.run_improve("score", str(path))
        self.assertEqual(done.returncode, 0, done.stderr)
        # precision 40/50; recall weights each stratum by its size: 40*60/50 = 48 found, 5*200/50 = 20 missed
        self.assertIn("labeled 100 of 100", done.stdout)
        self.assertIn("precision 0.8 (40/50", done.stdout)
        self.assertIn("recall 0.706 weighted (raw 40/45", done.stdout)
        self.assertIn("per stratum) fail", done.stdout)
        # 50/50 flagged right of 399, 1/50 unflagged missed of 5000: recall 399/499 = 0.7996 is under 0.8
        for r in flagged:
            r["label"] = "correction"
            key[r["id"]]["stratum_size"] = 399
        for i, r in enumerate(rest):
            r["label"] = "correction" if i < 1 else "question"
            key[r["id"]]["stratum_size"] = 5000
        save()
        Path(str(path)[:-6] + ".key.jsonl").write_text("".join(json.dumps(k) + "\n" for k in key.values()))
        edge = self.run_improve("score", str(path))
        self.assertIn("recall 0.8 weighted", edge.stdout)
        self.assertIn("per stratum) fail", edge.stdout)
        # exactly 0.8 both ways passes: 40/50 flagged right of 51, 6/50 unflagged missed of 85 (40.8 / 51), which
        # floating point puts at 0.7999999999999999
        for i, r in enumerate(flagged):
            r["label"] = "correction" if i < 40 else "other"
            key[r["id"]]["stratum_size"] = 51
        for i, r in enumerate(rest):
            r["label"] = "correction" if i < 6 else "question"
            key[r["id"]]["stratum_size"] = 85
        save()
        Path(str(path)[:-6] + ".key.jsonl").write_text("".join(json.dumps(k) + "\n" for k in key.values()))
        exact = self.run_improve("score", str(path))
        self.assertIn("precision 0.8 (40/50", exact.stdout)
        self.assertIn("recall 0.8 weighted", exact.stdout)
        self.assertIn("per stratum) pass", exact.stdout)
        path.write_text("not json\n")
        bad = self.run_improve("score", str(path))
        self.assertEqual(bad.returncode, 1)
        self.assertIn(":1: not a JSON object", bad.stderr)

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
                     ["mine", "--batch", "0"], ["score"], ["sample", "--seed", "1", "--seed", "2"],
                     ["decisions", "--weeks"], ["decisions", "--weeks", "x"], ["decisions", "--days", "1"]):
            done = self.run_improve(*args)
            self.assertEqual(done.returncode, 2, (args, done.stderr))
            self.assertIn("usage:", done.stderr)


CUR = monday(0) + timedelta(seconds=1)  # inside the current, partial week


def asked(seq, task="t1", options=("a: ship it", "b: wait"), key=None, at=CUR):
    return {"v": 3, "seq": seq, "at": iso(at), "kind": "ask", "task": task, "to": "human", "text": "which?",
            "options": list(options), **({"key": key} if key else {})}


def decision(seq, kind, verdict, reason="", ask=None, task="t1", sha="", at=CUR, ledger="cos-x", older=False,
             by="human"):
    """A decision as `ledger decide` records it; an older one names its ask only in its item id."""
    item = f"{ledger}:ask:#{ask}" if kind == "ask" else f"{ledger}:{kind}:{task}"
    return {"v": 3, "seq": seq, "at": iso(at), "kind": "decision", "by": by, "task": task, "item": item,
            "item_kind": kind, "verdict": verdict, "reason": reason, "sha": sha,
            **({"n": ask} if kind == "ask" and not older else {})}


class Decisions(unittest.TestCase):
    """`cos improve decisions` on ledgers in a temp state root."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.state = self.tmp / "state"
        self.out = self.state / "improve" / "decisions"
        self.env = {k: v for k, v in os.environ.items() if k not in ("LEDGER_DIR", "LEDGER_AS")}
        self.env.update(HOME=str(self.tmp / "home"), COS_STATE=str(self.state))

    def ledger(self, name, events):
        d = self.state / name
        d.mkdir(parents=True, exist_ok=True)
        with open(d / "events.jsonl", "a") as fh:
            fh.writelines(json.dumps(e) + "\n" for e in events)

    def run_decisions(self, weeks="2"):
        done = subprocess.run([sys.executable, str(SCRIPT), "decisions", "--weeks", weeks], capture_output=True,
                              text=True, env=self.env, preexec_fn=lambda: os.umask(0o022))
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def rows(self):
        return {r["id"]: r for p in self.out.glob("*-W*.json") for r in json.loads(p.read_text())["rows"]}

    def test_classes(self):
        opts, shared = ("a: ship it", "b: wait"), ("deploy: staging", "deploy: production")
        self.ledger("cos-x", [asked(n, options=() if n in (2, 3) else opts) for n in range(1, 11)] + [
            decision(11, "ready", "approve", task="t1", sha="s1"),
            decision(12, "ready", "reject", "fix the test", task="t2", sha="s2"),
            decision(13, "ask", "reject", "not now", ask=1),
            decision(14, "ask", "approve", "", ask=2),
            decision(15, "ask", "approve", "yes, and add a test", ask=3),
            decision(16, "ask", "approve", "a", ask=4),
            decision(17, "ask", "approve", "a: ship it", ask=5),
            decision(18, "ask", "approve", "b: after the release", ask=6),
            decision(19, "ask", "approve", "", ask=7),
            decision(20, "ask", "approve", "neither, do c", ask=8),
            decision(21, "ask", "approve", "a", ask=99),
            decision(22, "ask", "approve", "b", ask=10, older=True),
            decision(23, "ask", "note", "later", ask=9),
            decision(24, "stalled", "approve", task="t3", sha="s3"),
            decision(25, "ready", "approve", task="t4", sha="s4", by="lead"),
            asked(26, options=()), decision(27, "ask", "reject", "no", ask=26),
            asked(28, options=shared), decision(29, "ask", "approve", "deploy", ask=28),
            asked(30, options=shared), decision(31, "ask", "approve", "deploy: production", ask=30)])
        self.run_decisions()
        rows = self.rows()
        for name, seq, cls, option in (("a ready PR merged", 11, "agreed", None),
                                       ("a ready PR sent back", 12, "rejected", None),
                                       ("an ask rejected", 13, "rejected", None),
                                       ("an ask with no options approved bare", 14, "unclear", None),
                                       ("an ask with no options answered in words", 15, "unclear", None),
                                       ("an ask with no options rejected", 27, "unclear", None),
                                       ("an id two options share, as cos queue --next sends it", 29, "unclear", None),
                                       ("a shared id's whole option", 31, "other", "deploy: production"),
                                       ("the first option by its id", 16, "agreed", "a: ship it"),
                                       ("the first option whole", 17, "agreed", "a: ship it"),
                                       ("another option, with a reason", 18, "other", "b: wait"),
                                       ("an option ask approved with no reason", 19, "unclear", None),
                                       ("a reason no option names", 20, "free_text", None),
                                       ("an ask not in the ledger", 21, "unclear", None),
                                       ("an older decision found by its item id", 22, "other", "b: wait")):
            with self.subTest(name):
                self.assertEqual((rows[f"cos-x:{seq}"]["class"], rows[f"cos-x:{seq}"]["option"]), (cls, option))
        # a note, a stalled PR and a decision not the human's are no rows
        self.assertEqual(sorted(rows), sorted(f"cos-x:{n}" for n in (*range(11, 23), 27, 29, 31)))

    def test_options_as_the_queue_shows_them(self):
        # cos queue shows each option on one line, empty ones dropped, and the human's pick sends that text
        self.ledger("cos-x", [asked(1, options=("Ship the\nchange", "  ", "hold   it")),
                              decision(2, "ask", "approve", "Ship the change", ask=1),
                              asked(3, options=("\n", "Ship the\nchange", "hold   it")),
                              decision(4, "ask", "approve", "hold it", ask=3)])
        self.run_decisions()
        rows = self.rows()
        self.assertEqual([(rows[k]["class"], rows[k]["option"]) for k in ("cos-x:2", "cos-x:4")],
                         [("agreed", "Ship the change"), ("other", "hold it")])

    def test_one_row_per_item_and_key(self):
        abc = ("a: x", "b: y", "c: z")
        self.ledger("cos-x", [
            decision(1, "ready", "approve", task="t1", sha="s1"),
            decision(2, "ready", "approve", task="t1", sha="s1"),  # the same head again: the first wins
            decision(3, "ready", "approve", task="t1", sha="s2"),  # a new head is its own row
            asked(4, key="K"), decision(5, "ask", "approve", "a", ask=4),
            asked(6, key="K"), decision(7, "ask", "approve", "b", ask=6),  # asked again, answered otherwise
            asked(8, key="L"), decision(9, "ask", "approve", "a", ask=8),
            asked(10, key="L"), decision(11, "ask", "approve", "a", ask=10),  # asked again, answered alike
            asked(12, key="M", options=abc), decision(13, "ask", "approve", "b", ask=12),
            asked(14, key="M", options=abc), decision(15, "ask", "approve", "c", ask=14)])  # another other
        self.ledger("cos-y", [asked(1, key="K"), decision(2, "ask", "approve", "a", ask=1, ledger="cos-y")])
        self.run_decisions()
        rows = self.rows()
        self.assertEqual(sorted(rows), ["cos-x:1", "cos-x:13", "cos-x:3", "cos-x:5", "cos-x:9", "cos-y:2"])
        self.assertEqual({k: r["reversed"] for k, r in rows.items()},
                         {"cos-x:1": False, "cos-x:3": False, "cos-x:5": True, "cos-x:9": False, "cos-x:13": True,
                          "cos-y:2": False})

    def test_later_lesson(self):
        def say(seq, task, text):
            return {"v": 3, "seq": seq, "at": iso(CUR), "kind": "say", "task": task, "text": text}
        self.ledger("cos-x", [
            decision(1, "ready", "approve", task="t1", sha="s1"), say(2, "t1", "lesson: ran the tests late"),
            say(3, "t2", "lesson: before the decision"), decision(4, "ready", "approve", task="t2", sha="s2"),
            decision(5, "ready", "approve", task="t3", sha="s3"), say(6, "t3", "a note, no lesson"),
            decision(7, "ready", "approve", task="t4", sha="s4"), say(8, "t5", "lesson: another task's")])
        self.run_decisions()
        rows = self.rows()
        self.assertEqual({k: r["later_lesson"] for k, r in rows.items()},
                         {"cos-x:1": True, "cos-x:4": False, "cos-x:5": False, "cos-x:7": False})
        g = json.loads((self.out / f"{week(monday(0))}.json").read_text())["groups"]
        self.assertEqual([x["later_lesson"] for x in g], [1])

    def test_weekly_report(self):
        empty = self.run_decisions()
        self.assertIn(f"{week(monday(1))}: no decisions", empty)
        last = [asked(n, at=LAST) for n in range(1, 7)]
        last += [decision(6 + n, "ask", "approve", "a", ask=n, at=LAST) for n in range(1, 5)]
        self.ledger("cos-x", last + [
            decision(11, "ask", "approve", "b", ask=5, at=LAST), decision(12, "ask", "approve", "", ask=6, at=LAST),
            decision(13, "ready", "approve", task="t1", sha="s1"),
            decision(14, "ready", "approve", task="t2", sha="s2")])
        out = self.run_decisions()
        # the last 2 weeks, this one included; no tmp file left
        self.assertEqual(sorted(p.name for p in self.out.iterdir()),
                         sorted([f"{week(monday(0))}.json", f"{week(monday(1))}.json", "holdout.json", "shadow.jsonl",
                                 "run.lock"]))
        before, now = (json.loads((self.out / f"{week(monday(k))}.json").read_text()) for k in (1, 0))
        self.assertEqual((before["partial"], now["partial"]), (False, True))
        self.assertEqual(before["from"], monday(1).strftime("%Y-%m-%d"))
        # 4 agreed of 5 decided, the unclear one outside the denominator: Wilson 95% of 4/5 is [0.376, 0.964]
        self.assertEqual(before["groups"], [{"kind": "ask", "ledger": "cos-x", "n": 6, "agreed": 4, "other": 1,
                                             "free_text": 0, "rejected": 0, "unclear": 1, "agreement": 0.8,
                                             "wilson95": [0.376, 0.964], "saved": 4, "later_lesson": 0,
                                             "reversed": 0, "protected": False}])
        # a merge is protected: no interrupt saved; Wilson 95% of 2/2 is [0.342, 1.0]
        g = now["groups"][0]
        self.assertEqual((g["kind"], g["agreement"], g["wilson95"], g["saved"], g["protected"]),
                         ("ready", 1.0, [0.342, 1.0], None, True))
        self.assertIn(f"{week(monday(1))} ask cos-x: n 6, agreed 4, other 1, free-text 0, rejected 0, unclear 1, "
                      "agreement 0.8 [0.376, 0.964], saved 4", out)
        self.assertIn(f"{week(monday(0))} (partial) ready cos-x: n 2, agreed 2, other 0, free-text 0, rejected 0, "
                      "unclear 0, agreement 1.0 [0.342, 1.0], protected", out)
        self.assertEqual(stat.S_IMODE((self.state / "improve").stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(self.out.stat().st_mode), 0o700)
        self.assertEqual({stat.S_IMODE(p.stat().st_mode) for p in self.out.iterdir()}, {0o600})

    def history(self):
        """30 decided rows and one unclear, in three ledgers. The oldest 24 train: cos-x's asks agreed 18 times,
        cos-y's rejected 5, cos-z's agreed once. The newest 6 test: cos-x agreed and other, cos-y agreed, cos-z
        other, a merge and a merge sent back. The unclear row is the newest of all."""
        logs, at = {}, [monday(10)]

        def add(ledger, kind, verdict, reason=""):
            at[0] += timedelta(minutes=1)
            ev = logs.setdefault(ledger, [])
            if kind == "ask":
                ev.append(asked(len(ev) + 1, at=at[0]))
            ev.append(decision(len(ev) + 1, kind, verdict, reason, ask=len(ev) if kind == "ask" else None,
                              task=f"t{len(ev)}", at=at[0], ledger=ledger))
        for _ in range(18):
            add("cos-x", "ask", "approve", "a")
        for _ in range(5):
            add("cos-y", "ask", "reject", "no")
        add("cos-z", "ask", "approve", "a")
        add("cos-x", "ask", "approve", "a")
        add("cos-x", "ask", "approve", "b")
        add("cos-y", "ask", "approve", "a")
        add("cos-z", "ask", "approve", "b")
        add("cos-x", "ready", "approve")
        add("cos-x", "ready", "reject", "fix it")
        add("cos-x", "ask", "approve", "")
        for name, events in logs.items():  # cos-x, read first, holds both the oldest rows and the newest
            self.ledger(name, events)

    def test_holdout_split(self):
        self.history()
        out = self.run_decisions()
        h = json.loads((self.out / "holdout.json").read_text())
        self.assertEqual((h["rows"], h["train"], h["test"]), (30, 24, 6))
        self.assertIn("both predictors see the same split", h["notes"][0])
        # the baseline takes every recommendation: right on the 3 the human agreed with, wrong on 2 asks and a merge
        self.assertEqual(h["predictors"]["baseline"], {"n": 6, "guessed": 6, "correct": 3, "abstained": 0,
                                                       "false_approve": {"merge": 1, "ask": 2}, "saved": 2})
        # the bucket defers on cos-y (0 of 5 agreed in training) and on merges (none in training), and backs off
        # to every ask for cos-z (1 row): right on cos-x's agreed ask, wrong on cos-x's and cos-z's other
        self.assertEqual(h["predictors"]["bucket@1"], {"n": 6, "guessed": 3, "correct": 1, "abstained": 3,
                                                       "false_approve": {"merge": 0, "ask": 2}, "saved": 1})
        self.assertIn("holdout baseline: test 6 of 30, guessed 6, correct 3, false approves 1 merge 2 ask, "
                      "abstained 0, saved 2", out)

    def test_shadow_appends_each_row_once(self):
        self.history()
        out = self.run_decisions()
        path = self.out / "shadow.jsonl"
        first = [json.loads(x) for x in path.read_text().splitlines()]
        self.assertEqual(len(first), 31)  # every row, the unclear one too
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertEqual({x["predictor"] for x in first}, {"bucket@1"})
        self.assertEqual(first[-1]["label"], "unclear")
        # each guess learns only from the rows before it: cos-x's first 5 asks have too few to guess
        self.assertEqual([x["guess"] for x in first[:6]], ["ask"] * 5 + ["recommended"])
        self.assertIn("shadow bucket@1: rows 31 (new 31), guessed 23, correct 15, false approves 0 merge 7 ask", out)
        again = self.run_decisions()
        self.assertEqual(path.read_text().splitlines(), [json.dumps(x, sort_keys=True) for x in first])
        self.assertIn("rows 31 (new 0)", again)
        self.ledger("cos-z", [asked(5), decision(6, "ask", "approve", "a", ask=5, ledger="cos-z")])
        self.assertIn("rows 32 (new 1)", self.run_decisions())
        self.assertEqual(json.loads(path.read_text().splitlines()[-1])["id"], "cos-z:6")

    def test_a_recorded_guess_is_frozen(self):
        self.ledger("cos-x", [asked(1), decision(2, "ask", "approve", "a", ask=1)])
        path = self.out / "shadow.jsonl"
        self.out.mkdir(parents=True)
        # a guess this version would not make now (it has no history to guess from): a later run keeps it as recorded
        kept = json.dumps({"id": "cos-x:2", "predictor": "bucket@1", "kind": "ask", "label": "agreed",
                           "guess": "recommended", "recorded_at": "2026-01-01T00:00:00Z"}) + "\n"
        path.write_text(kept)
        self.assertIn("shadow bucket@1: rows 1 (new 0), guessed 1, correct 1", self.run_decisions())
        self.ledger("cos-x", [asked(3), decision(4, "ask", "approve", "b", ask=3)])
        self.run_decisions()
        lines = path.read_text().splitlines(keepends=True)
        self.assertEqual((lines[0], [json.loads(x)["id"] for x in lines]), (kept, ["cos-x:2", "cos-x:4"]))

    def test_shadow_rows_of_another_predictor_version(self):
        self.ledger("cos-x", [asked(1), decision(2, "ask", "approve", "a", ask=1)])
        path = self.out / "shadow.jsonl"
        self.out.mkdir(parents=True)
        old = {"id": "cos-x:2", "predictor": "bucket@0", "kind": "ask", "label": "agreed", "guess": "recommended"}
        path.write_text(json.dumps(old) + "\n")
        # an older version's row neither stops this version's guess nor counts in its summary
        self.assertIn("shadow bucket@1: rows 1 (new 1), guessed 0", self.run_decisions())
        self.assertEqual([json.loads(x)["predictor"] for x in path.read_text().splitlines()], ["bucket@0", "bucket@1"])

    def test_shadow_guesses_as_of_the_ask(self):
        t = [monday(3) + timedelta(minutes=m) for m in range(8)]
        events = []
        for n in range(4):  # 4 agreed: too few to guess
            events += [asked(2 * n + 1, at=t[n]), decision(2 * n + 2, "ask", "approve", "a", ask=2 * n + 1, at=t[n])]
        self.ledger("cos-x", events + [
            asked(9, at=t[4]), asked(10, at=t[4]),  # one dialog asks both
            decision(11, "ask", "approve", "a", ask=9, at=t[5]),  # the fifth agreed, enough to guess
            decision(12, "ask", "approve", "a", ask=10, at=t[6]),
            asked(13, at=t[7]), decision(14, "ask", "approve", "a", ask=13, at=t[7])])
        self.run_decisions()
        shadow = [json.loads(x) for x in (self.out / "shadow.jsonl").read_text().splitlines()]
        # both asks of the dialog guess from the 4 before it; the next ask learns from all 6
        self.assertEqual([(x["id"], x["guess"]) for x in shadow],
                         [(f"cos-x:{n}", "ask") for n in (2, 4, 6, 8, 11, 12)] + [("cos-x:14", "recommended")])

    def test_a_second_run_waits(self):
        self.ledger("cos-x", [asked(1), decision(2, "ask", "approve", "a", ask=1)])
        self.out.mkdir(parents=True)
        lock_file = self.out / "run.lock"
        with open(lock_file, "a") as lock:
            os.chmod(lock_file, 0o644)
            fcntl.flock(lock, fcntl.LOCK_EX)  # a first run holds it
            run = subprocess.Popen([sys.executable, str(SCRIPT), "decisions"], stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE, text=True, env=self.env)
            deadline = time.time() + 60
            # a run makes the lock file 0600, then waits on it: it must not finish meanwhile
            while run.poll() is None and stat.S_IMODE(lock_file.stat().st_mode) != 0o600 and time.time() < deadline:
                time.sleep(0.05)
            self.assertIsNone(run.poll(), "it ran while another run held the lock")
            self.assertFalse((self.out / "shadow.jsonl").exists())
        out, err = run.communicate(timeout=60)
        self.assertEqual(run.returncode, 0, err)
        self.assertIn("rows 1 (new 1)", out)


if __name__ == "__main__":
    unittest.main()
