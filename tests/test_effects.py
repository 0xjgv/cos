import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cos" / "bin"))
import effects  # noqa: E402
import prstate  # noqa: E402

AT = 1767225600  # 2026-01-01T00:00:00Z


def records(state, *extra):
    return [{"state": state, "updated_at": "2026-01-01T00:00:00Z"}, *extra]


class Classify(unittest.TestCase):
    def test_states_on_a_fixed_clock(self):
        self.assertEqual(effects.classify(records("blocked"), AT + 10 ** 6), "waiting_input")
        self.assertEqual(effects.classify(records("working"), AT + effects.HUNG_S - 1), "working")
        self.assertEqual(effects.classify(records("working"), AT + effects.HUNG_S), "hung")
        self.assertEqual(effects.classify(records("done"), AT), "idle")
        self.assertEqual(effects.classify(records("error"), AT), "error")
        self.assertEqual(effects.classify(records("odd"), AT), "unknown")

    def test_the_newest_record_dates_the_work(self):
        later = {"id": "sub", "state": "working", "updated_at": "2026-01-01T00:20:00Z"}
        self.assertEqual(effects.classify(records("working", later), AT + effects.HUNG_S), "working")


# As wt-impl reruns: fast-forward the worktree to origin/<branch>, then copy the root's untracked files
# .worktreeinclude matches when missing or older. $STUB/wt-calls logs each run; $STUB/wt-down fails it.
WT_IMPL = """#!/bin/sh
echo "$(pwd -P) $*" >>"$STUB/wt-calls"
[ -e "$STUB/wt-down" ] && { echo "wt: fetch failed" >&2; exit 1; }
wt=$(git worktree list --porcelain | awk -v b="branch refs/heads/$1" '/^worktree /{p = substr($0, 10)} $0 == b {print p}')
git -C "$wt" merge --ff-only --quiet "origin/$1" 2>/dev/null
git ls-files --others --ignored --exclude-from=.worktreeinclude | while IFS= read -r f; do
  [ -e "$wt/$f" ] && [ ! "$f" -nt "$wt/$f" ] && continue
  cp "$f" "$wt/$f"
done
echo "$wt"
"""


class RootHub(unittest.TestCase):
    """A repo's root on main tracking a bare origin, teammate t served from it, an untracked notes.md, and lead b's
    worktree on feat-b; effects.refresh_includes (wt-impl rerun)."""

    def setUp(self):
        self.tmp = Path(os.path.realpath(tempfile.mkdtemp()))
        self.addCleanup(shutil.rmtree, self.tmp)
        self.root, self.wt, self.other = self.tmp / "root", self.tmp / "wt-b", self.tmp / "other"
        stub = self.tmp / "stub"
        stub.mkdir()
        (stub / "wt-impl").write_text(WT_IMPL)
        (stub / "wt-impl").chmod(0o755)
        env = mock.patch.dict(os.environ, PATH=f"{stub}{os.pathsep}{os.environ['PATH']}", STUB=str(stub),
                              GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="t",
                              GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
        env.start()
        self.addCleanup(env.stop)
        self.stub = stub
        self.git("init", "-q", "-b", "main", str(self.root), cwd=self.tmp)
        (self.root / "teammates/t").mkdir(parents=True)
        (self.root / "teammates/t/PROFILE.md").write_text("role-1\n")
        (self.root / ".gitignore").write_text(".env\n.secret\n")
        (self.root / ".worktreeinclude").write_text(".env\n.secret\n")
        self.git("add", ".gitignore", ".worktreeinclude", "teammates")
        self.git("commit", "-qm", "one")
        self.git("clone", "-q", "--bare", str(self.root), str(self.tmp / "origin.git"), cwd=self.tmp)
        self.git("remote", "add", "origin", str(self.tmp / "origin.git"))
        self.git("fetch", "-q", "origin")
        self.git("branch", "-q", "-u", "origin/main")
        self.git("remote", "set-head", "origin", "main")
        (self.root / "notes.md").write_text("notes\n")
        self.git("worktree", "add", "-q", "-b", "feat-b", str(self.wt), "origin/main")
        (self.wt / "a.txt").write_text("work\n")
        self.git("add", "a.txt", cwd=self.wt)
        self.git("commit", "-qm", "a", cwd=self.wt)
        self.git("push", "-q", "-u", "origin", "feat-b", cwd=self.wt)
        self.git("clone", "-q", str(self.tmp / "origin.git"), str(self.other), cwd=self.tmp)

    def git(self, *args, cwd=None):
        return subprocess.run(["git", *args], cwd=cwd or self.root, check=True, capture_output=True,
                              text=True).stdout

    def includes(self):
        """stale: the root's .env newer than the worktree's; newer: the worktree's .secret edited after the root's."""
        (self.root / ".env").write_text("root-new\n")
        (self.wt / ".env").write_text("wt-old\n")
        os.utime(self.wt / ".env", (AT, AT))
        (self.root / ".secret").write_text("root-old\n")
        os.utime(self.root / ".secret", (AT, AT))
        (self.wt / ".secret").write_text("wt-new\n")

    def refresh(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            effects.refresh_includes({"id": "b", "fields": {"worktree": str(self.wt), "branch": "feat-b"}})
        calls = self.stub / "wt-calls"
        ran = calls.read_text().splitlines() if calls.exists() else []
        if calls.exists():
            calls.unlink()
        return ran, err.getvalue()

    def refreshed(self):
        self.assertEqual(self.refresh(), ([f"{self.root} feat-b"], ""))
        self.assertEqual((self.wt / ".env").read_text(), "root-new\n", "the stale copy is replaced")
        self.assertEqual((self.wt / ".secret").read_text(), "wt-new\n", "the newer copy is kept")

    def test_a_resume_reruns_wt_impl_from_the_root_keeping_the_leads_edits(self):
        self.includes()
        with open(self.wt / "a.txt", "a") as f:
            f.write("edit\n")
        (self.wt / "b.txt").write_text("new\n")
        self.refreshed()
        self.assertEqual(((self.wt / "a.txt").read_text(), (self.wt / "b.txt").read_text()), ("work\nedit\n", "new\n"))

    def test_a_failed_or_rootless_run_costs_one_stderr_line_and_raises_nothing(self):
        (self.stub / "wt-down").touch()
        ran, err = self.refresh()
        self.assertEqual(ran, [f"{self.root} feat-b"])
        self.assertEqual(err, f"cos: b: wt-impl feat-b failed in {self.root}: wt: fetch failed\n")
        (self.stub / "wt-down").unlink()
        shutil.rmtree(self.root)
        self.assertEqual(self.refresh(), ([], ""))


def task(name, state="active", owner="claude-code:c1", **more):
    return {"id": name, "lead": name, "state": state, "title": name, "updated": "2026-01-01T00:00:00Z",
            "fields": {"owner": owner} if owner else {}, **more}


def pane(name, owner="claude-code:c1"):
    return {"name": name, "owner": effects.owner_hash(owner), "session": "s1", "block": f"p-{name}"}


class LeadRules(unittest.TestCase):
    def test_lead_panes_match_the_lead_name_then_the_owner(self):
        t = task("a")
        self.assertEqual(effects.lead_panes(t, [pane("a"), pane("a", "claude-code:x"), pane("b")]),
                         ([pane("a"), pane("a", "claude-code:x")], [pane("a")]))
        self.assertEqual(effects.lead_panes(task("a", owner=None), [pane("a")]), ([pane("a")], []))

    def test_open_rows_give_each_open_tasks_after_and_wait(self):
        def waits(*tasks):
            return {t["id"]: (after, status) for t, after, _, status in effects.open_rows({"tasks": list(tasks)})}
        def t(name, state="active", **fields):
            row = task(name, state=state)
            row["fields"].update(fields)
            return row
        self.assertEqual(waits(t("a"), t("d", state="done")), {"a": ("-", "none")})
        self.assertEqual(waits(t("a", "blocked", wait_for="b"), t("b")), {"a": ("-", "waiting"), "b": ("-", "none")})
        self.assertEqual(waits(t("a", "blocked", wait_for="b"), t("b", "done"))["a"], ("-", "ready"))
        for why, rows in (("a dropped dependency", [t("a", "blocked", wait_for="b"), t("b", "dropped")]),
                          ("a missing one", [t("a", "blocked", wait_for="x")]),
                          ("a wait on a task that is not blocked", [t("a", wait_for="b"), t("b")]),
                          ("a self wait", [t("a", "blocked", wait_for="a")]),
                          ("a cycle", [t("a", "blocked", wait_for="b"), t("b", "blocked", wait_for="a")]),
                          ("a chain to an invalid wait", [t("a", "blocked", wait_for="b"), t("b", "blocked", wait_for="x")])):
            with self.subTest(why):
                self.assertEqual(waits(*rows)["a"], ("-", "invalid"))
        self.assertEqual(waits(t("a", "blocked", wait_for="b"), t("b", "blocked", wait_for="c"), t("c"))["a"],
                         ("-", "waiting"))
        self.assertEqual(waits(t("a", after="b"), t("b"))["a"], ("b", "none"))
        self.assertEqual(waits(t("a", after="b"), t("b", "done"))["a"], ("-", "none"), "an after on a done task is over")

    def test_ci_round_counts_a_shared_failed_check_for_the_same_owner(self):
        def red(sha, *checks, flags=("ci-failed",)):
            return {"sha": sha, "flags": list(flags), "checks": {"failed": [{"name": c} for c in checks]}}
        first = effects.ci_round(None, "pr", "o", red("s1", "unit", "lint"))
        self.assertEqual(first, {"pr": "pr", "owner": "o", "sha": "s1", "failed": ["lint", "unit"], "round": 1})
        self.assertIs(effects.ci_round(first, "pr", "o", red("s1", "unit")), first, "the same head counts once")
        self.assertEqual(effects.ci_round(first, "pr", "o", red("s2", "unit"))["round"], 2)
        self.assertEqual(effects.ci_round(first, "pr", "o", red("s2", "e2e"))["round"], 1, "another check starts over")
        self.assertEqual(effects.ci_round(first, "pr", "o2", red("s2", "unit"))["round"], 1, "a new owner starts over")
        vague = effects.ci_round(None, "pr", "o", red("s1", "checks failed"))
        self.assertEqual(effects.ci_round(vague, "pr", "o", red("s2", "checks failed"))["round"], 1)
        self.assertIsNone(effects.ci_round(first, "pr", "o", red("s2", flags=("conflict",))), "a conflict wake")


def node(**more):
    """A GraphQL PR node: open, mergeable, approved and green at head s1 on base b1, pushed at 01:00."""
    pr = {"state": "OPEN", "number": 1, "headRefOid": "s1", "baseRefOid": "b1", "mergeable": "MERGEABLE",
          "reviewDecision": "APPROVED", "author": {"login": "lead"},
          "commits": {"nodes": [{"commit": {"committedDate": "2026-01-01T01:00:00Z", "statusCheckRollup": {
              "state": "SUCCESS", "contexts": {"nodes": [{"name": "unit", "conclusion": "SUCCESS"}]}}}}]}}
    return {**pr, **more}


class PrState(unittest.TestCase):
    def test_a_ready_pr_has_no_flag_and_an_approvals_body_is_none(self):
        self.assertEqual((prstate.derive(node())["flags"], prstate.derive(node())["ready"]), ([], True))
        approved = prstate.derive(node(reviews={"nodes": [{"id": "r1", "author": {"login": "human"}, "state": "APPROVED",
                                                           "body": "LGTM", "submittedAt": "2026-01-01T02:00:00Z"}]}))
        self.assertEqual((approved["flags"], approved["ready"]), ([], True))
        asked = prstate.derive(node(comments={"nodes": [{"id": "c1", "author": {"login": "human"}, "body": "why?",
                                                         "createdAt": "2026-01-01T02:00:00Z"}]}))
        self.assertEqual((asked["flags"], asked["ready"]), (["pr-comments"], False))
        conflict = prstate.derive(node(mergeable="CONFLICTING"))
        self.assertEqual((conflict["flags"], conflict["ready"]), (["conflict"], False))

    def test_a_branch_read_asks_for_its_prs_heads_alone(self):
        tree, sent = "https://github.com/o/r/tree/feat", []
        pr = {"state": "OPEN", "number": 7, "url": "https://github.com/o/r/pull/7", "headRefName": "feat",
              "headRefOid": "s1", "headRepository": {"nameWithOwner": "o/r"}}

        def gh(url, *args, **kwargs):
            sent.append(args[-1])
            return json.dumps({"data": {"v": {"login": "me"}, "p0": {"pullRequests": {"nodes": [pr]}},
                                        "p1": {"pullRequest": node(url=pr["url"])}}})
        with mock.patch.object(prstate, "gh", gh):
            got = prstate.states([tree, pr["url"]])
        self.assertEqual(got[tree], {"state": "OPEN", "number": 7, "url": pr["url"], "branch": "feat", "sha": "s1",
                                     "head_repo": "o/r", "viewer": "me"})
        self.assertEqual(got[pr["url"]]["checks"]["rollup"], "SUCCESS")
        branch, one = sent[0].split("p0:")[1].split("p1:")
        self.assertNotIn("...pr", branch, "ten PRs of a branch at the full fragment cost 21 points a read")
        self.assertIn("...pr", one)
        with mock.patch.object(prstate, "gh", gh):
            prstate.states([tree])
        self.assertNotIn("fragment", sent[1], "GraphQL refuses a fragment no alias uses")

    def test_the_base_sha_is_in_a_conflicts_wake_key_alone(self):
        key = lambda **more: prstate.derive(node(**more))["wake_key"]
        self.assertNotEqual(key(mergeable="CONFLICTING"), key(mergeable="CONFLICTING", baseRefOid="b2"))
        self.assertTrue(key(mergeable="CONFLICTING").endswith("/b1"))
        red = {"commits": {"nodes": [{"commit": {"statusCheckRollup": {"state": "FAILURE", "contexts": {"nodes": [
            {"name": "unit", "conclusion": "FAILURE"}]}}}}]}}
        self.assertEqual(key(**red), key(**red, baseRefOid="b2"))


if __name__ == "__main__":
    unittest.main()
