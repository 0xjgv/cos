import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cos" / "bin"))
import effects  # noqa: E402
import prstate  # noqa: E402

AT = 1767225600  # 2026-01-01T00:00:00Z


def derive(pr, prior=None, now=AT):
    """The state PR.observe derives from the GraphQL node pr's facts, with prior as what it keeps (prstate.prior), at
    now."""
    return prstate.derive(prstate.github_facts(pr), prior or {}, now)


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
        # The chief's own task (no lead) has no pane, not one named after its id.
        self.assertEqual(effects.lead_panes(task("a", lead=None), [pane("a")]), ([], []))

    def test_open_rows_give_each_open_tasks_after_and_wait(self):
        def waits(*tasks):
            return {t["id"]: (after, status) for t, after, _, status in effects.open_rows({"tasks": list(tasks)})}
        def t(name, state="active", **fields):
            row = task(name, state=state)
            row["fields"].update(fields)
            return row
        self.assertEqual(waits(t("a"), t("d", state="done")), {"a": (None, "none")})
        self.assertEqual(waits(t("a", "blocked", wait_for="b"), t("b")), {"a": (None, "waiting"), "b": (None, "none")})
        self.assertEqual(waits(t("a", "blocked", wait_for="b"), t("b", "done"))["a"], (None, "ready"))
        for why, rows in (("a dropped dependency", [t("a", "blocked", wait_for="b"), t("b", "dropped")]),
                          ("a missing one", [t("a", "blocked", wait_for="x")]),
                          ("a wait on a task that is not blocked", [t("a", wait_for="b"), t("b")]),
                          ("a self wait", [t("a", "blocked", wait_for="a")]),
                          ("a cycle", [t("a", "blocked", wait_for="b"), t("b", "blocked", wait_for="a")]),
                          ("a chain to an invalid wait", [t("a", "blocked", wait_for="b"), t("b", "blocked", wait_for="x")])):
            with self.subTest(why):
                self.assertEqual(waits(*rows)["a"], (None, "invalid"))
        self.assertEqual(waits(t("a", "blocked", wait_for="b"), t("b", "blocked", wait_for="c"), t("c"))["a"],
                         (None, "waiting"))
        self.assertEqual(waits(t("a", after="b"), t("b"))["a"], ("b", "none"))
        for state in ("done", "dropped"):
            self.assertEqual(waits(t("a", after="b"), t("b", state))["a"], (None, "none"), f"an after on a {state} task "
                                                                                          "is over")
        # A name no task has, - among them, holds it: no name can be None, the value for no after.
        for name in ("ghost", "-"):
            self.assertEqual(waits(t("a", after=name))["a"], (name, "none"))
        # Over once its task's PR reads merged, before cos closes the task.
        rows = (t("a", after="b"), t("b"))
        for state, after in (("MERGED", None), ("OPEN", "b"), ("CLOSED", "b")):
            got = {r[0]["id"]: r[1] for r in effects.open_rows({"tasks": list(rows)}, {"b": {"state": state}})}
            self.assertEqual(got["a"], after, state)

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


BILLING = ("The job was not started because recent account payments have failed or your spending limit needs to be "
           "increased. Please check the 'Billing & plans' section in your settings")


def node(**more):
    """A GraphQL PR node: open, mergeable, approved and green at head s1 on base b1, pushed at 01:00."""
    pr = {"state": "OPEN", "number": 1, "headRefOid": "s1", "baseRefOid": "b1", "mergeable": "MERGEABLE",
          "baseRef": {"target": {"oid": "b1"}}, "reviewDecision": "APPROVED", "author": {"login": "lead"},
          "commits": {"nodes": [{"commit": {"committedDate": "2026-01-01T01:00:00Z", "statusCheckRollup": {
              "state": "SUCCESS", "contexts": {"nodes": [{"name": "unit", "conclusion": "SUCCESS"}]}}}}]}}
    return {**pr, **more}


class PrState(unittest.TestCase):
    def test_a_check_github_never_started_for_billing_is_blocked_not_failed(self):
        """Thumper's CLI scan since 2026-12-01: FAILURE in 2 s, no steps, one billing annotation (a real read)."""
        def rollup(*checks):
            state = "FAILURE" if any(c.get("conclusion") == "FAILURE" for c in checks) else "PENDING"
            return {"commits": {"nodes": [{"commit": {"committedDate": "2026-01-01T01:00:00Z", "statusCheckRollup": {
                "state": state, "contexts": {"nodes": list(checks)}}}}]}}
        scan = {"name": "scan", "status": "COMPLETED", "conclusion": "FAILURE", "detailsUrl": "https://x/job/1",
                "annotations": {"nodes": [{"message": BILLING}]}}
        unit = {"name": "unit", "status": "COMPLETED", "conclusion": "FAILURE", "detailsUrl": "https://x/job/2",
                "annotations": {"nodes": [{"message": "Process completed with exit code 1."}]}}
        blocked = derive(node(**rollup(scan)))
        self.assertEqual((blocked["flags"], blocked["checks"]["rollup"], blocked["checks"]["failed"], blocked["ready"]),
                         ([], "BLOCKED", [], False), "no ci-failed, so no WAKE")
        self.assertEqual(blocked["next"], "CI blocked: billing", "in its grace")
        graced = derive(node(**rollup(scan)), prstate.prior(None, {"sha": "s1", "no_checks_since": "2026-01-01T00:00:00Z"}),
                        time.time())
        self.assertTrue(graced["ready"], "ready as a PR with no checks is, once its grace passes")
        self.assertEqual(blocked["checks"]["blocked"], [{"name": "scan", "url": "https://x/job/1", "why": "billing"}])
        self.assertIn("checks: 0 pass, 0 fail, 0 pending · CI blocked: billing (scan)", prstate.show(blocked, None))
        task = {"id": "t1", "state": "review", "lead": "t1", "fields": {"pr": "https://x/pull/1", "branch": "b"}}
        board = prstate.render(*prstate.board_rows({"t1": dict(blocked, url="https://x/pull/1")}, "t1",
                                                          [(task, None, None, None)]))
        self.assertIn(" ci=BLOCKED (CI blocked: billing) review=APPROVED ", board)
        both = derive(node(**rollup(scan, unit)))
        self.assertEqual((both["flags"], both["checks"]["rollup"], [c["name"] for c in both["checks"]["failed"]]),
                         (["ci-failed"], "FAILURE", ["unit"]), "a real failure beside it still wakes, for itself alone")
        self.assertIn("failed: unit https://x/job/2", prstate.packet(dict(both, url="", key="k")))
        self.assertNotIn("scan", prstate.packet(dict(both, url="", key="k")))
        quoted = dict(scan, annotations={"nodes": [{"message": "Process completed with exit code 1."},
                                                  {"message": BILLING}]})
        self.assertEqual(derive(node(**rollup(quoted)))["flags"], ["ci-failed"], "a job that ran and quotes it")
        unread = rollup(scan)
        unread["commits"]["nodes"][0]["commit"]["statusCheckRollup"]["contexts"]["totalCount"] = 101
        self.assertEqual(derive(node(**unread))["flags"], ["ci-failed"], "a failure may hide past 100 checks")
        odd = derive(node(**rollup(dict(unit, conclusion="SUCCESS", annotations={"nodes": [None]}),
                                           dict(scan, annotations={"nodes": [None]}))))
        self.assertEqual(odd["flags"], ["ci-failed"], "a null annotation reads as no billing note")
        running = derive(node(**rollup(scan, {"name": "lint", "status": "IN_PROGRESS"})))
        self.assertEqual((running["checks"]["rollup"], running["ready"]), ("PENDING", False))
        self.assertIn("annotations(first:2){nodes{message}}", prstate.FRAGMENT, "the poller's one read carries it")

    def test_a_ready_pr_has_no_flag_and_an_approvals_body_is_none(self):
        self.assertEqual((derive(node())["flags"], derive(node())["ready"]), ([], True))
        approved = derive(node(reviews={"nodes": [{"id": "r1", "author": {"login": "human"}, "state": "APPROVED",
                                                           "body": "LGTM", "submittedAt": "2026-01-01T02:00:00Z"}]}))
        self.assertEqual((approved["flags"], approved["ready"]), ([], True))
        asked = derive(node(comments={"nodes": [{"id": "c1", "author": {"login": "human"}, "body": "why?",
                                                         "createdAt": "2026-01-01T02:00:00Z"}]}))
        self.assertEqual((asked["flags"], asked["ready"]), (["pr-comments"], False))
        conflict = derive(node(mergeable="CONFLICTING"))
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
        self.assertIn("baseRef{target{oid}}", sent[0], "GitHub holds a conflicting PR's baseRefOid; the base's head moves")
        with mock.patch.object(prstate, "gh", gh):
            prstate.states([tree])
        self.assertNotIn("fragment", sent[1], "GraphQL refuses a fragment no alias uses")

    def test_the_wake_packet_says_what_to_do_for_each_flag_in_order(self):
        s = derive(node(mergeable="CONFLICTING", baseRefName="main", reviewDecision="CHANGES_REQUESTED"))
        self.assertEqual(prstate.todo(s), ["merge main in and resolve the conflicts", "address the requested changes"])
        self.assertTrue(prstate.packet(dict(s, key="k")).endswith("\ndo: merge main in and resolve the conflicts; address the "
                                                   "requested changes; push once, end your turn."))

    def test_the_base_branchs_head_is_in_a_conflicts_wake_key_alone(self):
        key = lambda **more: derive(node(**more))["wake_key"]
        moved = {"baseRef": {"target": {"oid": "b2"}}}
        self.assertTrue(key(mergeable="CONFLICTING").endswith("/b1"))
        self.assertTrue(key(mergeable="CONFLICTING", **moved).endswith("/b2"), "GitHub keeps baseRefOid at b1")
        self.assertTrue(key(mergeable="CONFLICTING", baseRef=None, baseRefOid="b0").endswith("/b0"),
                        "a deleted base branch has no head: its baseRefOid stands in")
        red = {"commits": {"nodes": [{"commit": {"statusCheckRollup": {"state": "FAILURE", "contexts": {"nodes": [
            {"name": "unit", "conclusion": "FAILURE"}]}}}}]}}
        self.assertEqual(key(**red), key(**red, **moved))


OWNER = "claude-code:0wner"
LEAD = "claude-code:1ead"
PR = "https://github.com/o/r/pull/7"


class Guards(unittest.TestCase):
    """refusal(), lead_pr(), lead_conversation() and resume_lead(), the checks every resume path asks, against a stub
    gh, a real repo and temp rex-agents records and state."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        (self.tmp / "bin").mkdir()
        gh = self.tmp / "bin" / "gh"
        gh.write_text('#!/bin/sh\necho "$*" >>"$BOX/gh.log"\n[ "$1 $2" = "auth token" ] && exit 1\n'
                      # A branch's read (prstate.branch_prs) answers $BOX/prs.json; a PR's read (change.read) the
                      # state in $BOX/state.
                      'case "$*" in *"pullRequests(headRefName:"*) exec cat "$BOX/prs.json" ;; esac\n'
                      'if [ "$1 $2" = "api graphql" ]; then\n'
                      '  s=$(cat "$BOX/state") || exit 1\n'
                      '  printf \'{"data": {"p0": {"pullRequest": {"state": "%s", "headRefOid": "a1"}}}}\' "$s"; exit\n'
                      'fi\n'
                      'exit 1\n')
        gh.chmod(0o755)
        env = mock.patch.dict(os.environ, {"PATH": f"{self.tmp / 'bin'}:{os.environ['PATH']}", "BOX": str(self.tmp),
                                           "COS_STATE": str(self.tmp / "state"), "XDG_STATE_HOME": str(self.tmp / "xdg"),
                                           "COS_GH_BIN": str(gh)})
        env.start()
        self.addCleanup(env.stop)
        # Git and gh get the fixture's environment, not the caller's: a caller's GIT_DIR,
        # GIT_ALTERNATE_OBJECT_DIRECTORIES or config (an init.templateDir, say) could point git at another checkout than
        # the test's, and a BASH_ENV could reset BOX for cos-gh and the stub.
        for var in ["LEDGER_DIR", "BASH_ENV", "ENV", *(k for k in os.environ if k.startswith("GIT_"))]:
            os.environ.pop(var, None)
        os.environ.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_COUNT="1",
                          GIT_CONFIG_KEY_0="commit.gpgsign", GIT_CONFIG_VALUE_0="false")
        self.wt = self.tmp / "wt"
        git = lambda *a: subprocess.run(["git", "-C", str(self.wt), *a], check=True, capture_output=True,
                                        text=True).stdout.strip()
        subprocess.run(["git", "init", "-q", str(self.wt)], check=True)
        git("remote", "add", "origin", "https://github.com/o/r.git")
        git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "x")
        self.pushed = git("rev-parse", "HEAD")
        self.git = git
        record = self.tmp / "xdg" / "rex-agents" / "workers" / effects.owner_hash(OWNER) / "a.json"
        record.parent.mkdir(parents=True)
        record.write_text(json.dumps({"kind": "claude", "id": "1ead"}))
        self.address = None
        self.prs()
        self.board = {"tasks": [self.task()]}
        for patch in (mock.patch.object(effects, "conversation_address", lambda conv, timeout=60: self.address),
                      mock.patch.object(effects, "read_board", lambda env=None: self.board)):
            patch.start()
            self.addCleanup(patch.stop)

    def task(self, **fields):
        return {"id": "a", "lead": "a", "state": "active",
                "fields": {"owner": OWNER, "worktree": str(self.wt), "branch": "feat", **fields}}

    def prs(self, *prs):
        """GitHub's reply to the branch's read: each PR a node from o/r unless it names its headRepository."""
        (self.tmp / "prs.json").write_text(json.dumps({"data": {"repository": {"pullRequests": {"nodes": [
            {"headRepository": {"nameWithOwner": "o/r"}, **p} for p in prs]}}}}))

    def test_lead_pr_reads_the_recorded_pr_else_the_branchs_once_pushed(self):
        (self.tmp / "state").write_text("MERGED")
        self.assertEqual(effects.lead_pr(self.task(pr=PR)), (PR, "MERGED"))
        self.assertEqual(effects.lead_pr(self.task()), (None, "NONE"), "a branch never pushed has no PR")
        self.prs({"url": PR, "state": "MERGED", "headRefOid": self.pushed})
        self.assertEqual(effects.lead_pr(self.task()), (PR, "MERGED"), "its tracking ref pruned after the merge")
        self.assertEqual(effects.lead_pr(self.task(worktree=str(self.tmp / "gone"))), (None, None),
                         "an unreadable worktree is unknown")
        self.assertEqual(effects.lead_pr({"id": "a", "fields": {}}), (None, "NONE"), "no worktree or branch recorded")
        self.git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "y")
        self.git("update-ref", "refs/remotes/origin/feat", self.pushed)
        fork = {"headRepository": {"nameWithOwner": "someone/r"}}
        for prs, want in (([], (None, "NONE")),
                          ([{"url": PR, "state": "MERGED", "headRefOid": "0" * 40}], (None, "NONE")),
                          ([dict(fork, url=PR, state="OPEN", headRefOid="0" * 40)], (None, "NONE")),
                          ([{"url": PR, "state": "OPEN", "headRefOid": "0" * 40,
                             "headRepository": {"nameWithOwner": "O/R"}}], (PR, "OPEN")),
                          ([{"url": PR, "state": "MERGED", "headRefOid": self.pushed}], (PR, "MERGED")),
                          ([{"url": PR + "0", "state": "OPEN", "headRefOid": "0" * 40}], (PR + "0", "OPEN"))):
            self.prs(*prs)
            self.assertEqual(effects.lead_pr(self.task()), want, prs)
        for reply in ("", "not json", '{"data": {"repository": null}}', '{"data": {"repository": {}}}'):
            (self.tmp / "prs.json").write_text(reply)
            self.assertEqual(effects.lead_pr(self.task()), (None, None), f"a reply that does not parse: {reply!r}")
        # A listing whose nodes are no list of objects is unread, even beside the lead's held merged PR, which alone
        # reads (PR, "MERGED") above: a null row could be its open PR.
        merged = {"url": PR, "state": "MERGED", "headRefOid": self.pushed, "headRepository": {"nameWithOwner": "o/r"}}
        for nodes in ({}, [None], [merged, None]):
            (self.tmp / "prs.json").write_text(json.dumps({"data": {"repository": {"pullRequests": {"nodes": nodes}}}}))
            self.assertEqual(effects.lead_pr(self.task()), (None, None), f"nodes that are no list of objects: {nodes!r}")
        (self.tmp / "prs.json").unlink()
        self.assertEqual(effects.lead_pr(self.task()), (None, None))

    def test_lead_pr_reads_its_branchs_prs_newest_first_as_gh_pr_list_does(self):
        # Two ended PRs at heads the worktree holds: the first GitHub returns, the newest, is the lead's.
        self.git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "y")
        head = self.git("rev-parse", "HEAD")
        newer = {"url": PR, "state": "CLOSED", "headRefOid": head}
        older = {"url": PR + "0", "state": "MERGED", "headRefOid": self.pushed}
        for prs, want in (((newer, older), (PR, "CLOSED")), ((older, newer), (PR + "0", "MERGED"))):
            self.prs(*prs)
            self.assertEqual(effects.lead_pr(self.task()), want, prs)
        # The order and the rows are gh pr list --head <branch> --state all's: the query it sends (gh 2.106.1).
        read = [line for line in (self.tmp / "gh.log").read_text().splitlines() if "pullRequests(headRefName:" in line]
        self.assertEqual(len(read), 2, "one read per call")
        self.assertIn("-f h=feat ", read[0])
        self.assertIn("pullRequests(headRefName:$h,states:[OPEN,CLOSED,MERGED],first:30,"
                      "orderBy:{field:CREATED_AT,direction:DESC})", read[0])

    def test_lead_pr_takes_a_found_prs_state_from_the_listing_that_found_it(self):
        # Its head made it the lead's in that listing: a second read could find another state, MERGED here.
        (self.tmp / "state").write_text("MERGED")
        self.prs({"url": PR, "state": "OPEN", "headRefOid": "0" * 40})
        self.assertEqual(effects.lead_pr(self.task()), (PR, "OPEN"))
        # A row of its repository listing a state that is none of GitHub's three, or no head, could be its open PR, at
        # a head its worktree holds or not: whose PR it is stays unknown, so the lead is not resumed, even beside the
        # lead's own merged PR. A fork's such row is not one.
        merged = {"url": PR + "0", "state": "MERGED", "headRefOid": self.pushed}
        for state in ("", None, "DRAFT"):
            for head in (self.pushed, "0" * 40):
                self.prs({"url": PR, "state": state, "headRefOid": head})
                self.assertEqual(effects.lead_pr(self.task()), (None, None), (state, head))
                self.assertEqual(effects.pr_refusal(self.task()),
                                 ("unknown", "a's PR state cannot be read, so it is not resumed"))
        for state in ("OPEN", "MERGED"):
            for head in ("", None):
                for prs in (({"url": PR, "state": state, "headRefOid": head},),
                            (merged, {"url": PR, "state": state, "headRefOid": head})):
                    self.prs(*prs)
                    self.assertEqual(effects.lead_pr(self.task()), (None, None), prs)
        self.prs({"url": PR, "state": "", "headRefOid": "0" * 40, "headRepository": {"nameWithOwner": "someone/r"}})
        self.assertEqual(effects.lead_pr(self.task()), (None, "NONE"))
        self.prs({"url": PR, "state": "OPEN", "headRefOid": "", "headRepository": {"nameWithOwner": "someone/r"}})
        self.assertEqual(effects.lead_pr(self.task()), (None, "NONE"))
        self.assertNotIn("pullRequest(number:", (self.tmp / "gh.log").read_text(), "no second read")

    def test_lead_conversation_refuses_a_malformed_or_disputed_one(self):
        self.assertEqual(effects.lead_conversation(self.task()), LEAD)
        self.assertEqual(effects.lead_conversation(self.task(lead_conversation=LEAD)), LEAD)
        self.assertIsNone(effects.lead_conversation(self.task(lead_conversation="bad id")))
        self.assertIsNone(effects.lead_conversation(self.task(lead_conversation="claude-code:other")))

    def test_refusal_names_each_reason_a_lead_stays_down(self):
        self.assertIsNone(effects.refusal(self.task()))
        self.assertEqual(effects.refusal(self.task(), "claude-code:other")[0], "failed")
        self.address = effects.READ_FAILED
        self.assertEqual(effects.refusal(self.task())[0], "unknown")
        self.address = "lp/far"
        self.assertEqual(effects.refusal(self.task()), ("failed", "a's lead runs elsewhere (lp/far)"))
        self.assertIsNone(effects.refusal(self.task(), elsewhere=False))
        self.address = None
        self.git("update-ref", "refs/remotes/origin/feat", self.pushed)
        self.prs({"url": PR, "state": "MERGED", "headRefOid": self.pushed})
        self.assertEqual(effects.refusal(self.task()),
                         ("failed", f"a's PR {PR} is merged: ledger set a pr={PR}, then cos close a, never resume it"))
        mark = effects.end_mark(LEAD)
        mark.parent.mkdir(parents=True)
        mark.write_text("logout")
        self.assertTrue(effects.refusal(self.task())[1].startswith(f"a's PR {PR} is merged"),
                        "an ended PR is named first, with its cos close line")
        self.prs()
        self.assertEqual(effects.refusal(self.task()), ("failed", "a's lead exited cleanly, so cos never resumes it"))
        self.assertIsNone(effects.refusal(self.task(), clean=False), "a relaunch is a new conversation")

    def test_resume_lead_asks_again_after_its_refresh_and_launches_only_its_conversation(self):
        with mock.patch.object(effects, "refresh_includes", lambda t: None), \
                mock.patch.object(effects.leadpane, "run", side_effect=AssertionError("resumed")):
            self.assertEqual(effects.resume_lead("/s/x", self.task(pr=PR), "go", LEAD)[0], "unknown",
                             "an unread PR after the refresh is unknown, not failed")
            (self.tmp / "state").write_text("CLOSED")
            self.assertEqual(effects.resume_lead("/s/x", self.task(pr=PR), "go", LEAD)[0], "failed")
            self.assertEqual(effects.resume_lead("/s/x", self.task(), "go", "claude-code:other")[0], "failed")
        rex_agents = self.tmp / "bin" / "rex-agents"
        here = lambda ledger, command, execute, owner=None, ignore=None: execute(command)
        listed = "echo '{\"workers\": []}'"
        taken = "Error: Worker a already has a Rex pane; close it before relaunching"
        for status, body, want in ((listed, "exit 0", ("resumed", "rex-agents resume of a")),
                                   (listed, "echo 'Error: boom' >&2; exit 1",
                                    ("failed", "rex-agents resume of a failed: Error: boom")),
                                   # Refused while no pane of it runs (test_deliver has one that runs): failed.
                                   (listed, f"echo '{taken}' >&2; exit 1",
                                    ("failed", f"rex-agents resume of a failed: {taken}")),
                                   ("exit 1", "exit 0", ("unknown", "a: rex-agents status could not be read"))):
            rex_agents.write_text(f'#!/bin/sh\nif [ "$1" = status ]; then {status}; exit; fi\n{body}\n')
            rex_agents.chmod(0o755)
            with mock.patch.object(effects, "refresh_includes", lambda t: None), \
                    mock.patch.object(effects.leadpane, "run", here):
                self.assertEqual(effects.resume_lead("/s/x", self.task(), "go", LEAD), want)

    def test_resume_lead_refreshes_nothing_for_an_ended_pr_and_asks_reason_after_the_refresh(self):
        refreshed = []
        (self.tmp / "state").write_text("MERGED")
        with mock.patch.object(effects, "refresh_includes", refreshed.append), \
                mock.patch.object(effects.leadpane, "run", side_effect=AssertionError("resumed")):
            self.assertEqual(effects.resume_lead("/s/x", self.task(pr=PR), "go", LEAD)[0], "failed")
            self.assertEqual(refreshed, [], "an ended PR is refused before the worktree is touched")

            def comes_back(t):
                refreshed.append(t)
                self.address = "lp/far"
            with mock.patch.object(effects, "refresh_includes", comes_back):
                self.assertEqual(effects.resume_lead("/s/x", self.task(), "go", LEAD),
                                 ("failed", "a's lead runs elsewhere (lp/far)"))

    def test_resume_lead_never_resumes_a_task_dropped_during_its_refresh(self):
        def drop(t):
            self.board = {"tasks": [dict(self.task(), state="dropped")]}
        with mock.patch.object(effects, "refresh_includes", drop), \
                mock.patch.object(effects.leadpane, "run", side_effect=AssertionError("resumed")):
            self.assertEqual(effects.resume_lead("/s/x", self.task(), "go", LEAD),
                             ("failed", "a's task is dropped now, so it is not resumed"))

    def test_lead_pr_has_none_for_a_repository_with_no_github_origin(self):
        self.git("remote", "remove", "origin")
        self.assertEqual(effects.lead_pr(self.task()), (None, "NONE"))

    def test_lead_pr_finds_a_pruned_branchs_merged_pr_below_a_newer_local_commit(self):
        self.prs({"url": PR, "state": "MERGED", "headRefOid": self.pushed})
        self.git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "after")
        self.assertEqual(effects.lead_pr(self.task()), (PR, "MERGED"))

    def test_lead_pr_skips_an_older_pr_whose_head_is_already_on_main(self):
        old = self.pushed
        self.git("update-ref", "refs/remotes/origin/main", old)
        self.git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "new work")
        self.prs({"url": PR, "state": "MERGED", "headRefOid": old})
        self.assertEqual(effects.lead_pr(self.task()), (None, "NONE"))

    def test_lead_pr_finds_its_own_merged_pr_at_head_after_main_took_it_and_the_ref_was_pruned(self):
        self.git("update-ref", "refs/remotes/origin/main", self.pushed)
        self.prs({"url": PR, "state": "MERGED", "headRefOid": self.pushed})
        self.assertEqual(effects.lead_pr(self.task()), (PR, "MERGED"))

    def test_resume_lead_rechecks_the_pr_after_its_refresh(self):
        (self.tmp / "state").write_text("OPEN")

        def merge(t):
            (self.tmp / "state").write_text("MERGED")
        with mock.patch.object(effects, "refresh_includes", merge), \
                mock.patch.object(effects.leadpane, "run", side_effect=AssertionError("resumed")):
            self.board = {"tasks": [self.task(pr=PR)]}
            self.assertEqual(effects.resume_lead("/s/x", self.task(pr=PR), "go", LEAD)[0], "failed")

    def test_run_as_a_script_it_prints_the_refusal_for_cos_start(self):
        """resume asks refusal() for a lead with a rex-agents record; pr only its PR part."""
        mark = effects.end_mark(LEAD)
        mark.parent.mkdir(parents=True)
        mark.write_text("logout")
        env = dict(os.environ, REASON_NETWORK=str(self.tmp / "no-reason"))
        done = subprocess.run([sys.executable, str(Path(effects.__file__)), "resume"], input=json.dumps(self.task()), env=env,
                              capture_output=True, text=True)
        self.assertEqual((done.returncode, done.stdout), (1, "a's lead exited cleanly, so cos never resumes it\n"),
                         done.stderr)


class Holder(unittest.TestCase):
    """branch_holder(), which cos start asks whether another open task holds its branch, on a real repo and two temp
    ledgers whose boards a stub read_board answers."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.repo = self.tmp / "repo"
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        self.state = self.tmp / "state"
        for name in ("Proj", "sibling"):
            (self.state / name).mkdir(parents=True)
            (self.state / name / "events.jsonl").touch()
        self.boards = {"Proj": [], "sibling": []}
        patch = mock.patch.object(effects, "read_board",
                                  lambda env, **_: {"tasks": self.boards[Path(env["LEDGER_DIR"]).name]})
        patch.start()
        self.addCleanup(patch.stop)

    def holds(self, tid, branch="feat", state="active"):
        return {"id": tid, "state": state, "fields": {"repo": str(self.repo), "branch": branch}}

    def asked(self, ledger, task, branch="feat"):
        """branch_holder as `effects.py holder` asks it for cos start: the ledger is LEDGER_DIR, as typed, and the
        ledgers are the folders beside it."""
        with mock.patch.dict(os.environ, {"LEDGER_DIR": str(ledger)}):
            return effects.branch_holder(str(self.repo), branch, str(ledger), task)

    def own_ledger(self, spellings):
        """Each spelling of Proj, with the name its folder has beside it, is t1's own ledger and no other's."""
        proj = self.state / "Proj"
        self.boards["Proj"] = self.boards["link"] = [self.holds("t1")]
        for ledger, on_disk in spellings:
            with self.subTest(ledger=ledger):
                self.assertTrue(effects.same(ledger, proj))
                self.assertIsNone(self.asked(ledger, "t1"))
                self.assertEqual(self.asked(ledger, "t2"), (f"{os.path.dirname(os.path.abspath(ledger))}/{on_disk}", "t1"),
                                 "another task of its ledger holds it")
        # Another ledger's task of the same name is another task: the folder decides, never the name.
        self.boards = {"Proj": [], "link": [], "sibling": [self.holds("t1")]}
        for ledger, _ in spellings:
            if (ledger.parent / "sibling").is_dir():
                with self.subTest(other=ledger):
                    self.assertFalse(effects.same(ledger, self.state / "sibling"))
                    self.assertEqual(self.asked(ledger, "t1"),
                                     (f"{os.path.dirname(os.path.abspath(ledger))}/sibling", "t1"))

    def test_a_task_is_not_its_own_holder_when_its_ledger_is_named_through_a_link(self):
        # AGENTS.md's path-identity Check: a link and its target are one folder, and two folders are two.
        proj = self.state / "Proj"
        (self.tmp / "link").symlink_to(proj)
        (self.tmp / "states").symlink_to(self.state)
        self.own_ledger([(proj, "Proj"), (self.tmp / "link", "link"), (self.tmp / "states" / "Proj", "Proj"),
                         (Path(os.path.relpath(proj)), "Proj")])
        self.assertFalse(effects.same(self.state / "gone", self.state / "gone"), "a folder that is gone is no folder")

    def test_a_task_is_not_its_own_holder_when_its_ledger_is_typed_in_another_case(self):
        # The rest of that Check: on a disk that folds case, one folder in two cases is one.
        if not (self.state / "PROJ").exists():
            self.skipTest("this disk keeps case apart")
        self.own_ledger([(self.state / "proj", "Proj"), (self.state / "PROJ", "Proj"),
                         (Path(str(self.tmp).upper()) / "state" / "pROJ", "Proj")])

    def test_an_ended_task_another_branch_and_another_repo_hold_nothing_and_an_unread_board_is_no_answer(self):
        proj, other = self.state / "Proj", self.tmp / "other"
        subprocess.run(["git", "init", "-q", str(other)], check=True)
        self.boards["sibling"] = [self.holds("a", state="done"), self.holds("b", state="dropped"),
                                  self.holds("c", branch="fix"), dict(self.holds("d"), fields={
                                      "repo": str(other), "branch": "feat"})]
        self.assertIsNone(self.asked(proj, "t1"))
        self.assertEqual(self.asked(proj, "t1", "fix"), (str(self.state / "sibling"), "c"))
        with mock.patch.object(effects, "read_board", lambda env, **_: None):
            self.assertEqual(self.asked(proj, "t1"), (effects.READ_FAILED, str(proj)))


class RexStatusWait(unittest.TestCase):
    """How long each reader waits for rex-agents status --all, against a stub that answers in 2 s, with a reader's
    limit (REX_STATUS_S) at 1 s and the per-minute supervisors' (SUPERVISOR_S) at 15 s."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        stub = self.tmp / "bin" / "rex-agents"
        stub.parent.mkdir()
        stub.write_text("#!/bin/sh\nsleep 2\necho '{\"workers\": []}'\n")
        stub.chmod(0o755)
        (self.tmp / "home").mkdir()
        env = {"PATH": f"{stub.parent}:{os.environ['PATH']}", "COS_STATE": str(self.tmp / "state"),
               "HOME": str(self.tmp / "home")}
        for patch in (mock.patch.dict(os.environ, env), mock.patch.object(effects, "REX_STATUS_S", 1),
                      mock.patch.object(effects, "SUPERVISOR_S", 15)):
            patch.start()
            self.addCleanup(patch.stop)
        os.environ.pop("LEDGER_DIR", None)

    def test_the_per_minute_supervisors_wait_past_a_readers_limit_and_cos_board_does_not(self):
        import board
        import restart
        import watchdog
        for name, main in (("watchdog", watchdog.main), ("restart-stale", restart.main)):
            with mock.patch("sys.stderr", io.StringIO()) as err, contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(["--auto"]), 0, f"{name} --auto: {err.getvalue()}")
        with mock.patch("sys.stderr", io.StringIO()) as err, contextlib.redirect_stdout(io.StringIO()):
            got = board.show_tasks({"tasks": [{"id": "a", "state": "active", "fields": {}}]}, dict(os.environ), {},
                                   False, False)
        self.assertEqual((got, err.getvalue()),
                         (1, "cos: rex-agents status --all timed out after 1 s\ncos board: Rex read failed\n"))


# Read at import, before any test can change the environment: scripts/test.py sets BUMP to this.
UNDER_MAKE_TEST = os.environ.get("BUMP") == "leaked-bump"


class MakeTestEnv(unittest.TestCase):
    @unittest.skipUnless(UNDER_MAKE_TEST, "runs under make test's environment")
    def test_a_pop_up_under_make_test_reaches_no_one(self):
        """make test points REASON_NETWORK where nothing runs: a test that forgets its Reason stub sends nothing."""
        # First, so a missing guard fails here and the pop-up below never reaches the human.
        self.assertFalse(os.access(effects.REASON, os.X_OK), f"{effects.REASON} runs: a test could pop up the human")
        import deliver
        with mock.patch.object(deliver.machine, "notify_to", return_value="someone/cos-actions"):
            self.assertFalse(deliver.popup("cos: a test that forgot its stub"))

    @unittest.skipUnless(UNDER_MAKE_TEST, "runs under make test's environment")
    def test_cos_verify_s_invocation_does_not_reach_the_tests(self):
        """`cos verify` runs make test with COS_INVOKED_AS="cos verify": a script's rerun line would name it."""
        self.assertFalse(os.environ.get("COS_INVOKED_AS"), "cos-start would name `cos verify` as itself")


if __name__ == "__main__":
    unittest.main()
