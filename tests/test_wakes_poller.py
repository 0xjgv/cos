import contextlib
import io
import json
import os
import sqlite3
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wake_harness import URL, Wakes, conv, pr_facts, sub  # noqa: E402

import prstate  # noqa: E402
import review_queue  # noqa: E402
import wakes  # noqa: E402

# gh as prstate.read calls it through cos-gh: each `api graphql` call's variables go to gh.log, or to probe.log for a
# probe, whose fragment asks for no title, and its batched reply comes from the fixtures in $STUB,
# pr-<owner>-<repo>-<n>.json a PR's node and branch-<owner>-<repo>-<branch>.json the open PR nodes of a branch;
# gh-down-<owner> fails every call that reads that owner, probe-down-<owner> each probe of it, their text, if any, gh's
# stderr, and probe-slow-<owner> stalls each; queries.log keeps each query; gh-errors-<owner>.json holds GitHub's errors for that owner's batch, an error's path starting #<n> for PR n's
# alias (left out of a batch without PR n), printed with the reply before gh exits 1, as gh does; any other call fails.
GH = r'''
import json, os, sys, time
stub, args = os.environ["STUB"], sys.argv[1:]
if args[:2] != ["api", "graphql"]:
    sys.exit(1)
vals = dict(a.split("=", 1) for a in args[2:] if "=" in a and not a.startswith("query="))
query = next(a for a in args if a.startswith("query="))
light = "fragment" in query and "title" not in query
with open(f"{stub}/queries.log", "a") as f:
    f.write(json.dumps(["probe" if light else "gh", query]) + "\n")
if light and os.path.exists(f"{stub}/probe-slow-{vals['o0']}"):
    time.sleep(20)
with open(f"{stub}/{'probe' if light else 'gh'}.log", "a") as f:
    f.write(" ".join(f"{k}={v}" for k, v in sorted(vals.items())) + "\n")
if os.path.exists(f"{stub}/gh-down-{vals['o0']}"):
    with open(f"{stub}/gh-down-{vals['o0']}") as f:
        sys.exit(f.read() or 1)
if light and os.path.exists(f"{stub}/probe-down-{vals['o0']}"):
    with open(f"{stub}/probe-down-{vals['o0']}") as f:
        sys.exit(f.read())

def load(name):
    try:
        with open(f"{stub}/{name}.json") as f:
            return json.load(f)
    except OSError:
        return None

data, i = {"v": {"login": "me"}}, 0
while f"o{i}" in vals:
    repo = f"{vals[f'o{i}']}-{vals[f'r{i}']}"
    data[f"p{i}"] = ({"pullRequest": load(f"pr-{repo}-{vals[f'n{i}']}")} if f"n{i}" in vals else
                     {"pullRequests": {"nodes": load(f"branch-{repo}-{vals[f'h{i}']}") or []}})
    i += 1
errors = load(f"gh-errors-{vals['o0']}") or []
aliases = {f"#{vals[f'n{j}']}": f"p{j}" for j in range(i) if f"n{j}" in vals}
errors = [e for e in errors if not str((e.get("path") or [""])[0]).startswith("#") or e["path"][0] in aliases]
for e in errors:
    e["path"] = [aliases.get(e["path"][0], e["path"][0]), *e["path"][1:]] if e.get("path") else e.get("path")
print(json.dumps({"data": data, **({"errors": errors} if errors else {})}))
sys.exit("gh: " + errors[0]["message"] if errors else 0)
'''
BILLING = ("The job was not started because recent account payments have failed or your spending limit needs to be "
           "increased. Please check the 'Billing & plans' section in your settings")
TREE = "https://github.com/o/r/tree/{}"


def node(n, state="OPEN", sha="a1", branch="feat", **more):
    """PR n of o/r as GitHub's GraphQL gives it: no checks, mergeable, no review."""
    return {"state": state, "number": n, "title": f"PR {n}", "url": URL.format(n), "headRefName": branch,
            "headRefOid": sha, "baseRefName": "main", "baseRefOid": "b0", "headRepository": {"nameWithOwner": "o/r"},
            "author": {"login": "me"}, "mergeable": "MERGEABLE", "reviewDecision": None, **more}


def checks(*nodes, committed="2026-01-01T00:00:00Z"):
    """A node's commits field: one commit at committed whose rollup holds nodes."""
    state = "FAILURE" if any(n.get("conclusion") == "FAILURE" for n in nodes) else \
        "PENDING" if any(n.get("status") == "IN_PROGRESS" for n in nodes) else "SUCCESS"
    return {"commits": {"nodes": [{"commit": {"committedDate": committed, "statusCheckRollup": {
        "state": state, "contexts": {"nodes": list(nodes)}}}}]}}


class Polled(Wakes):
    """A Wakes mixin whose passes read GitHub as cos serve's do, through prstate.read, cos-gh and the gh above."""

    def setUp(self):
        super().setUp()
        self.stubs, bin_dir = self.dir / "stub", self.dir / "bin"
        for d in (self.stubs, bin_dir):
            d.mkdir()
        (self.dir / "gh.py").write_text(GH)
        gh = bin_dir / "gh"
        gh.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{self.dir / "gh.py"}" "$@"\n')
        gh.chmod(0o755)
        env = mock.patch.dict(os.environ, {"COS_GH_BIN": str(gh), "STUB": str(self.stubs)})
        env.start()
        self.addCleanup(env.stop)

    def fixture(self, name, data):
        (self.stubs / f"{name}.json").write_text(json.dumps(data))

    def tick(self):
        """One pass at the test's clock, its reads from the gh above; what it printed on stderr."""
        with contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertTrue(wakes.tick(self.clock, self.fx))
        return err.getvalue()

    def reads(self, log="gh"):
        """The PR numbers and branches of each gh call that reads in full, in order; of each probe with log "probe"."""
        try:
            lines = (self.stubs / f"{log}.log").read_text().splitlines()
        except OSError:
            return []
        return [sorted(v for k, v in (kv.split("=", 1) for kv in line.split()) if k[0] in "nh") for line in lines]

    def push(self, n, k, sha, at, branch="feat"):
        wakes.push("o/r", branch, sub(n, k, via="push", push={"sha": sha, "at": at}), now=self.t)

    def branch(self, name):
        return wakes.read().get(("Branch", f"o/r {name}"), {})

    def docs(self):
        """Every PR and branch doc."""
        return {k: v for k, v in wakes.read().items() if k[0] in ("PR", "Branch")}


class PollerTests(Polled, unittest.TestCase):
    def test_a_tick_observes_each_pr_once_per_slot_with_its_state(self):
        prs = {1: node(1, sha="s1", mergeable="CONFLICTING"), 2: node(2, state="MERGED")}
        for n, pr in prs.items():
            self.fixture(f"pr-o-r-{n}", pr)
            self.subscribe(n, 1)
        self.tick()
        self.assertEqual(self.reads(), [["1", "2"]], "both PRs in one call")
        for n, pr in prs.items():
            want = dict(prstate.derive(prstate.github_facts(pr), prstate.prior(), self.t), viewer="me",
                        read_at=wakes.iso(self.t))
            self.assertEqual(self.state(n)["last"], json.loads(json.dumps(want)))
        self.assertEqual(self.state(1)["last"]["mergeable"], "CONFLICTING")
        self.assertEqual(self.state(2)["last"]["state"], "MERGED")
        self.tick()
        self.assertEqual(self.reads(), [["1", "2"]], "nothing is due again at the same time")
        for _ in range(2):
            self.t += wakes.POLL
            self.tick()
        self.assertEqual(self.reads(), [["1", "2"], ["1"], ["1"]], "the merged PR, its end notice told, leaves the reads")

    def test_a_failed_read_skips_the_tick_and_keeps_the_loop(self):
        # PR 1's wake is held (its ack timer not due), PR 2 is ready and watched but its pop-up failed, and a push on
        # PR 1's branch at its head waits for the read that promotes it: a pass whose every read fails changes none of
        # them but each key's next read and the cause it keeps, and says so.
        self.fixture("pr-o-r-1", node(1, mergeable="CONFLICTING"))
        self.fixture("pr-o-r-2", node(2, branch="other", reviewDecision="APPROVED", **checks(
            {"name": "unit", "conclusion": "SUCCESS"})))
        self.fixture("branch-o-r-feat", [node(1)])
        self.subscribe(1, 1)
        self.subscribe(2, 1)
        self.fx.failing.add("--notify")
        self.assertEqual(self.tick(), "")
        self.assertEqual((self.state(1)["pending"]["phase"], self.state(2)["last"]["ready"]), ("delivered", True))
        self.assertEqual(len(self.popups(2)), 1)
        self.fx.failing.clear()
        self.push(1, 2, "a1", int(self.t))
        (self.stubs / "gh-down-o").touch()
        self.t += wakes.POLL
        before = self.docs()
        err = self.tick()
        cause = "gh exited 1: no output"
        self.assertEqual(err, f"cos wakes: GitHub answered none of 2 PR reads ({cause}); nothing observed, each is read "
                              "again at its delay\n")
        self.assertGreater(len(self.reads()), 1, "the pass asked")
        after = self.docs()
        for key, delay in ((("PR", URL.format(1)), wakes.POLL), (("PR", URL.format(2)), wakes.POLL),
                           (("Branch", "o/r feat"), wakes.HOT)):
            self.assertEqual(after[key].pop("due"), self.t + delay, key)
            before[key].pop("due")
        self.assertEqual(after, before)
        self.assertEqual((len(self.popups(2)), len(self.sends(1))), (1, 1))
        (self.stubs / "gh-down-o").unlink()
        self.t += wakes.POLL
        self.assertEqual(self.tick(), "")
        self.assertEqual(self.state(1)["last"]["read_at"], wakes.iso(self.t))
        self.assertEqual([s["conv"] for s in self.state(1)["subscribers"]], [conv(1, 1), conv(1, 2)])
        self.assertEqual(len(self.popups(2)), 2, "the ready pop-up is tried again at the next read")

    def test_a_failed_read_stores_nothing_but_its_next_read_until_a_read_works(self):
        down = self.stubs / "gh-down-o"
        down.write_text("warning: slow\ngh: Bad credentials (HTTP 401)\n")
        for n in (1, 2):
            self.fixture(f"pr-o-r-{n}", node(n, branch="other"))
            self.subscribe(n, 1)
        self.push(3, 1, "s3", int(self.t), branch="lone")
        cause = "gh exited 1: gh: Bad credentials (HTTP 401)"
        keys = [("PR", URL.format(1)), ("PR", URL.format(2)), ("Branch", "o/r lone")]
        self.assertEqual(self.tick(), f"cos wakes: GitHub answered none of 2 PR reads ({cause}); nothing observed, each "
                                      "is read again at its delay\n")
        docs = self.docs()
        self.assertEqual({k: sorted(docs[k]) for k in keys}, {k: ["due", "subscribers"] for k in keys},
                         "no cause stored")
        self.assertEqual({k: docs[k]["due"] for k in keys}, dict.fromkeys(keys, self.t + wakes.POLL))
        self.t += wakes.POLL
        self.tick()
        self.assertEqual(self.reads(), [["1", "2", "lone"]] * 2,
                         "a batch that printed no JSON is never read again one key at a time")
        self.assertEqual(["last" in self.state(n) for n in (1, 2)], [False, False])
        down.unlink()
        self.t += wakes.POLL
        self.assertEqual(self.tick(), "")
        self.assertEqual(self.state(2)["last"]["sha"], "a1")

    def test_a_pr_an_error_names_stores_nothing_and_the_rest_of_the_batch_is_observed(self):
        # PR 2's node reads whole but for the field GitHub would not read, which its error names.
        self.fixture("pr-o-r-1", node(1, sha="s1"))
        self.fixture("pr-o-r-2", node(2, sha="s2", commits={"nodes": [{"commit": {"statusCheckRollup": None}}]}))
        self.fixture("gh-errors-o", [{"type": "FORBIDDEN", "message": "Resource not accessible",
                                      "path": ["#2", "pullRequest", "commits", "nodes", 0, "commit", "statusCheckRollup"]}])
        self.subscribe(1, 1)
        self.subscribe(2, 1)
        self.assertEqual(self.tick(), "")
        self.assertEqual(("last" in self.state(2), self.sends(2)), (False, []), "nothing of the PR the error names is stored")
        self.assertEqual(self.state(1)["last"]["sha"], "s1")
        (self.stubs / "gh-errors-o.json").unlink()
        self.t += wakes.POLL
        self.tick()
        self.assertEqual(self.state(2)["last"]["sha"], "s2")

    def test_a_branch_read_beside_the_one_pr_github_cannot_read_is_still_promoted(self):
        # The read's only PR is unread, and the read is kept: a pass that set it all aside would promote nothing.
        now = int(self.t)
        self.fixture("gh-errors-o", [{"type": "NOT_FOUND", "path": ["#1", "pullRequest"], "message": "no PR 1"}])
        self.fixture("branch-o-r-feat", [node(3, sha="s3")])
        self.fixture("pr-o-r-3", node(3, sha="s3"))
        self.subscribe(1, 1)
        self.push(3, 1, "s3", now)
        self.assertEqual(self.tick(), "")
        self.assertEqual(self.branch("feat"), {"pr": {"url": URL.format(3), "at": now}})
        self.t += wakes.POLL
        self.tick()
        self.assertEqual(self.state(3)["last"]["sha"], "s3")
        self.assertNotIn("last", self.state(1))

    def test_a_branch_whose_read_step_fails_moves_its_own_next_read_on(self):
        # The step that fails costs that branch alone, and its next read waits a poll, not the next pass.
        now = int(self.t)
        self.fixture("branch-o-r-feat", [node(3, sha="s3")])
        self.push(3, 1, "s3", now)
        with mock.patch.object(prstate, "find_pr", side_effect=RuntimeError("boom")):
            self.assertIn("cos wakes: Branch o/r feat: branch_read: RuntimeError: boom", self.tick())
        self.assertEqual(self.branch("feat")["due"], self.t + wakes.POLL)
        self.tick()
        self.assertEqual(self.reads(), [["feat"]], "the branch waits its poll")

    def test_a_failed_read_of_a_doc_out_of_the_reads_writes_no_row(self):
        # A doc gone before its failed read is applied gets no row back.
        wakes.observed(URL.format(9), None, None, self.t, self.clock, self.fx)
        self.assertEqual(self.docs(), {})

    def test_a_failed_read_of_a_pr_whose_stored_last_holds_no_checks_reads_again_at_the_poll(self):
        # A last an earlier build stored with its lifecycle alone: the failed read is kept and reads again at the poll.
        wakes.subscribe(URL.format(9), sub(9, 1), now=self.t)
        self.put(9, lambda doc: doc.update(last={"state": "OPEN", "sha": "s9", "url": URL.format(9)}))
        with contextlib.redirect_stderr(io.StringIO()) as err:
            wakes.apply({URL.format(9): None}, {URL.format(9): "gh timed out after 60 s"}, self.clock, self.fx, {},
                        self.t)
        self.assertEqual(err.getvalue(), "")
        self.assertEqual(self.state(9)["due"], self.t + wakes.POLL)

    def test_a_branch_promotes_to_the_pr_at_its_push(self):
        now = int(self.t)
        self.fixture("branch-o-r-feat", [node(3, sha="s2")])
        self.fixture("pr-o-r-3", node(3, sha="s2"))
        self.push(3, 1, "s1", now - 10)
        self.push(3, 2, "s2", now)
        self.tick()
        self.assertEqual(self.reads(), [["feat"]])
        self.assertEqual(self.branch("feat"), {"pr": {"url": URL.format(3), "at": now}})
        got = self.state(3)["subscribers"]
        self.assertEqual([(s["conv"][-1], s["via"], s["push"], s["status"]) for s in got],
                         [("1", "push", {"sha": "s1", "at": now - 10}, "active"),
                          ("2", "push", {"sha": "s2", "at": now}, "active")])
        self.tick()
        self.assertEqual(self.reads(), [["feat"], ["3"]], "the PR is read, the branch no more")

    def test_a_reused_branch_promotes_to_the_new_pr_not_the_merged_one(self):
        self.fixture("pr-o-r-1", node(1, state="MERGED", sha="old"))
        self.fixture("pr-o-r-2", node(2, sha="new"))
        self.fixture("branch-o-r-feat", [node(2, sha="new")])
        self.subscribe(1, 9)
        self.push(2, 1, "new", int(self.t))
        self.tick()
        self.assertEqual([s["conv"] for s in self.state(2)["subscribers"]], [conv(2, 1)])
        self.assertEqual([s["conv"] for s in self.state(1)["subscribers"]], [conv(1, 9)])
        self.assertEqual(self.branch("feat")["pr"]["url"], URL.format(2))

    def test_a_reused_branch_with_no_open_pr_is_not_promoted_to_an_older_pr_read_open_before_this_pass(self):
        # PR 1's last read, open at the branch's old head, is from an earlier pass: this pass reads the branch alone.
        self.fixture("pr-o-r-1", node(1, sha="old"))
        self.subscribe(1, 9)
        self.tick()
        self.fixture("branch-o-r-feat", [])
        self.push(2, 1, "new", int(self.t))
        self.tick()
        self.assertEqual(self.reads(), [["1"], ["feat"]])
        self.assertEqual([s["push"]["sha"] for s in self.branch("feat")["subscribers"]], ["new"])
        self.assertEqual([s["conv"] for s in self.state(1)["subscribers"]], [conv(1, 9)])

    def test_a_branch_whose_pr_merged_unseen_promotes_to_the_known_pr_at_its_push(self):
        self.fixture("pr-o-r-5", node(5, state="MERGED", sha="x"))
        self.fixture("pr-o-r-6", node(6, state="MERGED", sha="y", branch="other"))
        self.push(5, 1, "x", int(self.t))
        self.push(6, 1, "z", int(self.t), branch="other")
        self.subscribe(5, 9)
        self.subscribe(6, 9)
        self.tick()
        self.assertEqual([s["conv"] for s in self.state(5)["subscribers"]], [conv(5, 9), conv(5, 1)])
        self.assertEqual(self.branch("feat"), {"pr": {"url": URL.format(5), "at": int(self.t)}})
        self.assertEqual([s["push"]["sha"] for s in self.branch("other")["subscribers"]], ["z"])
        self.assertIn("due", self.branch("other"))
        self.assertEqual([s["conv"] for s in self.state(6)["subscribers"]], [conv(6, 9)])

    def test_prune_clears_a_branch_a_week_after_its_last_push(self):
        self.push(1, 1, "a", 100, branch="old")
        self.push(1, 1, "b", int(self.t), branch="live")
        self.run_pass()
        self.assertEqual(self.branch("old"), {})
        self.assertEqual(len(self.branch("live")["subscribers"]), 1)
        self.assertIn("due", self.branch("live"))

    def test_an_ended_pr_leaves_the_poller_and_a_push_or_a_watch_brings_it_back_reopened(self):
        now = int(self.t)
        self.fixture("pr-o-r-7", node(7, sha="s1"))
        self.fixture("branch-o-r-feat", [node(7, sha="s1")])
        self.push(7, 1, "s1", now - 10)
        self.tick()
        self.tick()
        self.assertEqual(self.reads(), [["feat"], ["7"]])
        self.fixture("pr-o-r-7", node(7, state="CLOSED", sha="s1"))
        self.fixture("branch-o-r-feat", [])
        self.t += wakes.POLL
        self.tick()
        self.assertEqual(("ended" in self.state(7), "due" in self.state(7)), (True, False))
        read = len(self.reads())
        self.fixture("pr-o-r-7", node(7, sha="s1"))
        self.fixture("branch-o-r-feat", [node(7, sha="s1")])
        for _ in range(3):
            self.t += wakes.POLL
            self.tick()
        self.assertEqual((len(self.reads()), "ended" in self.state(7)), (read, True), "a reopen with no push is unread")
        self.fixture("pr-o-r-7", node(7, sha="s2"))
        self.fixture("branch-o-r-feat", [node(7, sha="s2")])
        self.push(7, 1, "s2", now)
        self.tick()
        self.tick()
        st = self.state(7)
        self.assertEqual((st["subscribers"][0]["push"], st["last"]["state"], "ended" in st, "due" in st),
                         ({"sha": "s2", "at": now}, "OPEN", False, True))
        self.fixture("pr-o-r-7", node(7, state="CLOSED", sha="s2"))
        self.t += wakes.POLL
        self.tick()
        self.assertEqual(("ended" in self.state(7), "due" in self.state(7)), (True, False))
        self.fixture("pr-o-r-7", node(7, sha="s2"))
        got = wakes.subscribe(URL.format(7), sub(7, 1, via="push", push={"sha": "s2", "at": now}), now=self.t)
        self.assertEqual(got, {"changed": True})
        self.tick()
        self.assertEqual((self.state(7)["last"]["state"], "ended" in self.state(7), "due" in self.state(7)),
                         ("OPEN", False, True))

    def test_a_closed_pr_whose_end_notice_goes_unknown_is_read_so_a_reopen_with_no_push_wakes_its_subscriber(self):
        # PR 7's end notice to session 1 goes unknown at each read that finds it closed, which ends nothing and keeps
        # the PR in the reads: GitHub reopens it with no push, and its next read finds it open, clears its end and wakes
        # session 1.
        failed = checks({"name": "unit", "conclusion": "FAILURE", "detailsUrl": ""})
        self.fixture("pr-o-r-7", node(7, state="CLOSED", **failed))
        self.subscribe(7, 1)
        self.fx.replies[conv(7, 1)] = "unknown"
        for _ in range(2):
            self.tick()
            self.t += wakes.POLL
        self.fixture("pr-o-r-7", node(7, **failed))
        del self.fx.replies[conv(7, 1)]
        self.tick()
        st = self.state(7)
        self.assertEqual((self.reads(), st["last"]["state"], [k for k in wakes.ENDS if k in st]),
                         ([["7"], ["7"], ["7"]], "OPEN", []))
        self.assertEqual([r["reply"]["result"] for r in self.deliveries(7)], ["unknown", "unknown", "delivered"])
        self.assertEqual([e.split("\n")[0] for e in self.sends(7)], [f"send a7/s1 WAKE ci-failed · {URL.format(7)} @ a1"])

    def test_an_ended_pr_watched_again_is_read_once_tells_the_watcher_nothing_and_leaves(self):
        # Session 2 watches PR 1 after it left the reads: the read that finds it merged takes it out again, and an
        # entry added after the end gets no end notice and no close.
        self.fixture("pr-o-r-1", node(1, state="MERGED"))
        wakes.subscribe(URL.format(1), {"conv": conv(1, 1), "via": "watch"}, now=self.t)
        self.tick()
        self.assertEqual(("ended" in self.state(1), "due" in self.state(1)), (True, False))
        self.assertEqual(wakes.subscribe(URL.format(1), {"conv": conv(1, 2), "via": "watch"}, now=self.t),
                         {"changed": True})
        self.t += wakes.POLL
        self.tick()
        self.t += wakes.POLL
        self.tick()
        self.assertEqual((self.reads(), "due" in self.state(1)), ([["1"], ["1"]], False))
        for close in (False, True):
            self.assertEqual([r["request"]["conv"] for r in self.deliveries(1, close)], [conv(1, 1)])

    def test_promote_refuses_another_repos_pr(self):
        # o/other#1's head is on o/r's branch feat, at the push: it is no PR of o/r, so the branch keeps its push.
        other = "https://github.com/o/other/pull/1"
        self.fixture("pr-o-other-1", node(1, sha="s1", url=other))
        wakes.subscribe(other, sub(1, 9), now=self.t)
        self.push(1, 1, "s1", int(self.t))
        self.tick()
        self.assertEqual(wakes.read()[("PR", other)]["last"]["head_repo"], "o/r")
        self.assertEqual([s["conv"] for s in wakes.read()[("PR", other)]["subscribers"]], [conv(1, 9)])
        self.assertEqual([s["conv"] for s in self.branch("feat")["subscribers"]], [conv(1, 1)])

    def test_a_close_left_unknown_goes_at_its_bound_though_the_pr_reopens_with_no_push_or_watch(self):
        # PR 5 closes and its one subscriber is told, so the PR leaves the reads; its close_idle answers unknown
        # (deliver could not file its item), and GitHub reopens the PR with no push or cos watch, which goes unseen:
        # the close goes again at the bound and files the item.
        self.fixture("pr-o-r-5", node(5, state="CLOSED", sha="x"))
        self.subscribe(5, 1)
        self.fx.closes[("close_idle", conv(5, 1))] = "unknown: the auto-close item was not written"
        self.tick()
        self.assertEqual(("ended" in self.state(5), "due" in self.state(5)), (True, False))
        self.fixture("pr-o-r-5", node(5, sha="x"))
        self.t += 330
        self.tick()
        self.t += 300
        self.tick()
        self.assertEqual(self.reads(), [["5"]])
        self.assertEqual([("close" if "close" in r["request"] else "close_idle", r["reply"]["result"])
                          for r in self.deliveries(5, close=True)], [("close_idle", "unknown"), ("close", "delivered")])

    def test_a_watch_after_the_end_reads_the_pr_a_read_of_another_missed_as_it_reopened(self):
        # PR 5 closes and its one subscriber, session 1, is told, so the PR leaves the reads; while a pass's read of
        # PR 6 is out, GitHub reopens PR 5 with a conflict and session 2 runs cos watch on it: the next pass reads
        # PR 5, open, and wakes session 1, session 2 next.
        self.fixture("pr-o-r-5", node(5, state="CLOSED", sha="x"))
        self.fixture("pr-o-r-6", node(6, branch="other"))
        self.subscribe(5, 1)
        self.subscribe(6, 1)
        self.tick()

        def reopening(keys):
            got = prstate.read(keys)
            self.fixture("pr-o-r-5", node(5, sha="x", mergeable="CONFLICTING"))
            wakes.subscribe(URL.format(5), sub(5, 2), now=self.t)
            return got
        self.t += 1
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertTrue(wakes.tick(self.clock, self.fx, reopening))
        self.t += 1
        self.tick()
        self.assertEqual(self.reads(), [["5", "6"], ["6"], ["5", "6"]])
        [wake] = [r["request"] for r in self.deliveries(5) if not r["request"].get("fyi")]
        self.assertEqual((wake["conv"], wake["packet"].split(" ")[:2]), (conv(5, 1), ["WAKE", "conflict"]))
        self.assertIn("\nnext if you don't answer: a5/s2\n", wake["packet"])

    def test_an_ended_pr_whose_repo_turns_unreadable_after_a_push_at_its_head_is_pruned_a_week_after_its_end(self):
        # Session 1's push moves onto PR 5, which merges, and session 1 is told, so the PR leaves the reads; session 1
        # pushes the merged head again, then the repo turns unreadable: the PR is pruned a week after its end.
        self.fixture("branch-o-r-feat", [node(5, sha="x")])
        self.fixture("pr-o-r-5", node(5, sha="x"))
        self.live(5, 1)
        self.push(5, 1, "x", int(self.t))
        self.tick()
        self.tick()
        self.fixture("pr-o-r-5", node(5, state="MERGED", sha="x"))
        self.fixture("branch-o-r-feat", [])
        self.t += 60
        self.tick()
        ended = self.state(5)["ended"]
        self.push(5, 1, "x", int(self.t))
        self.t += 60
        self.tick()
        (self.stubs / "gh-down-o").touch()
        self.t += 60
        self.tick()
        self.assertEqual((self.reads()[2:], "due" in self.state(5)), ([["5"], ["feat"], ["feat"]], False))
        self.t = prstate.epoch(ended["at"]) + wakes.PRUNE_S
        self.tick()
        self.assertEqual(self.state(5), {})

    def test_an_ended_pr_a_watch_puts_back_in_the_reads_is_pruned_a_week_after_its_end_though_its_reads_fail(self):
        # Session 2's cos watch after PR 5's end makes it due a read, which fails, and fails again each time: the PR
        # is still pruned a week after its end.
        self.fixture("pr-o-r-5", node(5, state="MERGED", sha="x"))
        self.subscribe(5, 1)
        self.tick()
        ended = self.state(5)["ended"]
        self.subscribe(5, 2)
        (self.stubs / "gh-down-o").touch()
        self.t += 60
        self.tick()
        self.assertEqual((self.reads(), "due" in self.state(5)), ([["5"], ["5"]], True))
        self.t = prstate.epoch(ended["at"]) + wakes.PRUNE_S
        self.tick()
        self.assertEqual(self.state(5), {})


class ProbeTests(Polled, unittest.TestCase):
    """Each pass probes the PRs whose full read is not due, and reads in full each one that changed since its last."""
    POLL_S, SETTLE_MIN = "330", "10"

    def node(self, n, updated="2026-01-01T00:00:00Z", comment="C0", review="R0", reply=False, **more):
        """PR n's fixture: a green PR, old enough to read at the cold delay, with one open thread, its newest comment and
        review as named; with reply, one in that thread, which GitHub also lists as a review with no body, R1."""
        at = {"author": {"login": "rev"}, "body": "look", "createdAt": "2026-01-02T00:00:00Z",
              "submittedAt": "2026-01-02T00:00:00Z", "state": "COMMENTED"}
        reviews = [dict(at, id=review), *([dict(at, id="R1", body="")] if reply else [])]
        said = [{"id": f"RC{i}", "author": {"login": "rev"}, "body": body, "url": f"u{i}"}
                for i, body in enumerate(["rename this", "still there"][:2 if reply else 1])]
        self.fixture(f"pr-o-r-{n}", node(n, updatedAt=updated, comments={"nodes": [dict(at, id=comment)]},
                                         reviews={"nodes": reviews}, reviewThreads={"nodes": [
                                             {"id": "T1", "isResolved": False, "path": "a.py", "line": 3,
                                              "comments": {"nodes": said[:1]}, "replies": {"nodes": said}}]},
                                         **checks({"name": "unit", "conclusion": "SUCCESS"}), **more))

    def quiet(self, *ns):
        """PRs ns after their first full read and the one that confirms its wake, none due until the cold delay ends."""
        for n in ns:
            self.node(n)
            self.subscribe(n, 1)
        self.tick()
        self.t += 60
        self.tick()
        for n in ns:
            self.assertEqual(self.state(n)["due"], self.t + 330)
        for log in ("gh", "probe"):
            (self.stubs / f"{log}.log").unlink(missing_ok=True)

    def test_a_quiet_pr_with_a_new_comment_review_or_reply_is_read_in_the_next_pass_and_an_unchanged_one_is_not(self):
        for i, new in enumerate(({"comment": "C1", "updated": "2026-01-02T00:00:09Z"},
                                 {"review": "R1", "updated": "2026-01-02T00:00:09Z"},
                                 {"reply": True},
                                 {"review": "R1"},
                                 {"comment": "C1"}, {"updated": "2026-01-02T00:00:09Z"})):
            with self.subTest(new):
                a, b = 2 * i + 1, 2 * i + 2
                self.quiet(a, b)
                self.t += 60
                self.tick()
                self.assertEqual(self.reads(), [])
                self.node(a, **new)
                self.t += 60
                self.tick()
                self.assertEqual(self.reads(), [[str(a)]])
                self.assertEqual(self.reads("probe")[-1], sorted([str(a), str(b)]))
                self.put(a, lambda doc: doc.pop("due"))  # out of the next case's reads
                self.put(b, lambda doc: doc.pop("due"))

    def test_a_new_comment_or_a_reply_wakes_its_session_two_passes_on(self):
        for n, new in ((1, {"comment": "C1"}), (2, {"reply": True})):
            with self.subTest(new):
                self.quiet(n)
                before = len(self.sends(n))
                self.node(n, **new)
                for sent in (0, 1, 1):
                    self.t += 60
                    self.tick()
                    self.assertEqual(len(self.sends(n)) - before, sent)

    def test_the_queries_ask_for_what_the_probe_compares_and_for_each_checks_app(self):
        self.quiet(1)
        self.t += 60
        self.tick()
        asked = dict(json.loads(line) for line in (self.stubs / "queries.log").read_text().splitlines())
        for kind, fields in (("probe", ("updatedAt", "comments(last:1){nodes{id}}", "reviews(last:1){nodes{id}}")),
                             ("gh", (" updatedAt ", " comments(last:100){nodes{id author{__typename login} body url createdAt}}",
                                     " reviews(last:100){nodes{id author{__typename login} state body url submittedAt}}",
                                     "... on CheckRun{name status conclusion startedAt detailsUrl ",
                                     " checkSuite{id app{slug} workflowRun{event workflow{id}}}"))):
            for field in fields:
                self.assertIn(field, asked[kind])

    def failing(self, keys):
        return dict.fromkeys(keys), dict.fromkeys(keys, "HTTP 502")

    def test_a_held_wake_is_confirmed_at_the_next_pass_after_a_slow_probe_and_a_failed_read(self):
        self.quiet(1)
        start, before = self.t, len(self.sends(1))
        self.node(1, comment="C1")

        def slow(keys):
            self.t += 6
            return prstate.marks(keys)
        self.t = start + 60
        self.assertTrue(wakes.tick(self.clock, self.fx, probe=slow))
        self.t = start + 120
        with contextlib.redirect_stderr(io.StringIO()):
            wakes.tick(self.clock, self.fx, self.failing)
        self.assertEqual((self.state(1)["due"], len(self.sends(1))), (start + 180, before))
        self.t = start + 180
        self.tick()
        self.assertEqual(len(self.sends(1)), before + 1)

    def test_a_failed_read_of_a_changed_pr_leaves_its_own_next_read_where_it_was(self):
        self.quiet(1)
        due = self.state(1)["due"]
        self.node(1, comment="C1")
        self.t = due - 30
        tried = []
        with contextlib.redirect_stderr(io.StringIO()):
            wakes.tick(self.clock, self.fx, lambda keys: tried.append(keys) or self.failing(keys))
        self.assertEqual((tried, self.state(1)["due"]), ([[URL.format(1)]], due))
        self.t = due
        with contextlib.redirect_stderr(io.StringIO()):
            wakes.tick(self.clock, self.fx, self.failing)
        self.assertEqual(self.state(1)["due"], due + 330, "a due its own read used is spent")

    def test_a_stalled_probe_ends_within_its_one_limit_and_what_came_in_counts(self):
        urls = ["https://github.com/{}/r/pull/1".format(o) for o in ("o", "slow1", "slow2")]
        self.node(1)
        for owner in ("slow1", "slow2"):
            (self.stubs / f"probe-slow-{owner}").touch()
        began = time.monotonic()
        with mock.patch.object(prstate, "PROBE_S", 3):
            got, why = prstate.marks(urls)
        self.assertLess(time.monotonic() - began, 5)
        self.assertEqual(got, {urls[0]: ["2026-01-01T00:00:00Z", "C0", "R0"], urls[1]: None, urls[2]: None})
        self.assertRegex(why[urls[1]], r"^gh timed out after [0-9.]+ s$")
        self.assertEqual(why[urls[2]], "the probe's 3 s ran out")

    def test_a_pr_whose_full_read_is_due_is_not_probed_nor_is_an_ended_one(self):
        self.quiet(1)
        self.fixture("pr-o-r-2", node(2, state="CLOSED"))
        self.subscribe(2, 1)
        self.t += 330
        self.tick()
        self.assertEqual((self.reads(), self.reads("probe")), ([["1", "2"]], []))
        self.t += 60
        self.tick()
        self.assertEqual((self.reads(), self.reads("probe")), ([["1", "2"]], [["1"]]))

    def test_feedback_that_lands_after_the_full_reads_answer_is_found_though_probes_and_reads_fail_between(self):
        self.quiet(1)

        def landing(keys):
            got = prstate.read(keys)
            self.node(1, review="R1")
            return got
        self.t += 330
        self.assertTrue(wakes.tick(self.clock, self.fx, landing))
        self.assertEqual((self.reads(), self.reads("probe")), ([["1"]], []))
        down = self.stubs / "probe-down-o"
        down.write_text("HTTP 502\n")
        self.t += 60
        self.tick()
        self.assertEqual(self.reads(), [["1"]])
        down.unlink()
        self.t += 60
        with contextlib.redirect_stderr(io.StringIO()):
            wakes.tick(self.clock, self.fx, lambda keys: (dict.fromkeys(keys), dict.fromkeys(keys, "HTTP 502")))
        self.t += 60
        self.tick()
        self.assertEqual((self.reads(), len(self.reads("probe"))), ([["1"], ["1"]], 3))
        self.assertEqual(self.state(1)["last"]["mark"], ["2026-01-01T00:00:00Z", "C0", "R1"])

    def test_a_probe_that_fails_says_why_in_one_line_and_changes_no_doc(self):
        self.quiet(1, 2)
        self.node(1, comment="C1")
        (self.stubs / "probe-down-o").write_text("warning: slow\ngh: Bad\x1b[2J credentials (HTTP 401)\n")
        before = self.docs()
        self.t += 60
        self.assertEqual(self.tick(), "cos wakes: the probe could not read 2 of 2 PRs (gh exited 1: gh: Bad credentials "
                                      "(HTTP 401)); each is read at its delay\n")
        self.assertEqual((self.docs(), self.reads(), self.reads("probe")), (before, [], [["1", "2"]]))

    def test_a_pr_the_probe_cannot_read_costs_the_others_nothing(self):
        self.quiet(1, 2)
        before = self.state(2)
        self.node(1, comment="C1")
        self.fixture("gh-errors-o", [{"type": "NOT_FOUND", "path": ["#2", "pullRequest"], "message": "no PR 2"}])
        self.t += 60
        self.assertEqual(self.tick(), "cos wakes: the probe could not read 1 of 2 PRs (NOT_FOUND: no PR 2); each is read "
                                      "at its delay\n")
        self.assertEqual((self.reads(), self.state(2)), ([["1"]], before))

    def test_a_pr_an_earlier_build_stored_with_no_mark_is_read_once_and_wakes_nobody_again(self):
        self.quiet(1)
        sent = len(self.sends(1))
        self.put(1, lambda doc: doc["last"].pop("mark"))
        for _ in range(3):
            self.t += 60
            self.tick()
        self.assertEqual((self.reads(), len(self.sends(1))), ([["1"]], sent))

    def test_a_branch_of_a_changed_prs_repo_is_read_with_it_so_a_merge_at_its_push_reaches_its_pusher(self):
        self.quiet(1)
        self.fixture("branch-o-r-feat", [])
        self.push(1, 2, "a1", int(self.t) - 33 * 60)
        self.tick()
        self.node(1, updated="2026-01-02T00:00:09Z", state="MERGED")
        self.t += 60
        self.tick()
        self.assertEqual(self.reads(), [["feat"], ["1", "feat"]])
        self.assertEqual([s["conv"] for s in self.state(1)["subscribers"]], [conv(1, 1), conv(1, 2)])


class CadenceTests(Polled, unittest.TestCase):
    """A PR or branch is read again at the hot delay (60 s) while something is about to change, else at the cold
    one (330 s here); a wake is held for a confirming read, up to 10 minutes."""
    POLL_S, SETTLE_MIN = "330", "10"

    def due_in(self, doc):
        return doc["due"] - self.t

    def test_a_pending_check_or_a_fresh_head_reads_at_the_hot_delay(self):
        self.fixture("pr-o-r-1", node(1, **checks({"name": "e2e", "status": "IN_PROGRESS"})))
        self.fixture("pr-o-r-2", node(2, **checks({"name": "e2e", "conclusion": "SUCCESS"},
                                                   committed=wakes.iso(self.t))))
        self.subscribe(1, 1)
        self.subscribe(2, 1)
        self.tick()
        self.assertEqual((self.due_in(self.state(1)), self.due_in(self.state(2))), (60, 60))
        self.t += 60 - wakes.DRIFT_S - 1
        self.tick()
        self.assertEqual(self.reads(), [["1", "2"]])
        self.t += 1  # within DRIFT_S of its due
        self.tick()
        self.assertEqual(self.reads(), [["1", "2"], ["1", "2"]])

    def test_a_merge_state_github_is_still_computing_reads_at_the_hot_delay_until_it_shows_the_conflict(self):
        green = checks({"name": "e2e", "conclusion": "SUCCESS"})
        self.fixture("pr-o-r-1", node(1, mergeable="UNKNOWN", **green))
        self.fixture("pr-o-r-2", node(2, state="CLOSED", mergeable="UNKNOWN", **green))
        self.subscribe(1, 1)
        self.subscribe(2, 1)
        self.fx.replies[conv(2, 1)] = "unknown"  # its end notice never lands, so the closed PR stays in the reads
        self.tick()
        self.assertEqual((self.due_in(self.state(1)), self.due_in(self.state(2))), (60, 330))
        self.assertEqual(self.state(1)["last"]["flags"], [])
        self.fixture("pr-o-r-1", node(1, mergeable="CONFLICTING", **green))
        self.t += 60
        self.tick()
        self.assertEqual(self.state(1)["last"]["flags"], ["conflict"])
        self.assertEqual([s.split("\n")[0] for s in self.sends(1)], [f"send a1/s1 WAKE conflict · {URL.format(1)} @ a1"])
        self.assertEqual(self.due_in(self.state(1)), 330)

    def test_an_idle_pr_reads_at_the_cold_delay(self):
        self.fixture("pr-o-r-1", node(1, **checks({"name": "e2e", "conclusion": "SUCCESS"})))
        self.subscribe(1, 1)
        self.tick()
        self.assertEqual(self.due_in(self.state(1)), 330)
        self.t += 330 - wakes.DRIFT_S - 1
        self.tick()
        self.assertEqual(self.reads(), [["1"]])
        self.t += 1
        self.tick()
        self.assertEqual(self.reads(), [["1"], ["1"]])

    def test_a_hot_pr_is_read_at_each_pass_however_long_its_read_takes_or_late_its_pass_starts(self):
        # Passes a minute apart, each starting a little late or early, and a read that takes 10 s: the next read is due
        # 60 s after the read began, and a pass reads a key due within DRIFT_S of its start.
        self.fixture("pr-o-r-1", node(1, **checks({"name": "e2e", "status": "IN_PROGRESS"})))
        self.subscribe(1, 1)
        start = self.t

        def slow(keys):
            got = prstate.read(keys)
            self.t += 10
            return got
        for at in (0.3, 60.1, 120.2):
            self.t = start + at
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertTrue(wakes.tick(self.clock, self.fx, slow))
        self.assertEqual(self.reads(), [["1"]] * 3)

    def test_a_branch_with_no_pr_reads_at_the_hot_delay_only_while_its_push_is_fresh(self):
        self.push(1, 1, "a", int(self.t), branch="fresh")
        self.push(1, 1, "a", int(self.t) - 31 * 60, branch="stale")
        self.tick()
        self.assertEqual((self.due_in(self.branch("fresh")), self.due_in(self.branch("stale"))), (60, 330))

    def test_a_pending_branch_is_read_with_its_repos_due_pr_so_a_merge_at_its_push_reaches_its_pusher(self):
        # Session 1's push is 33 minutes old, so its branch reads at the cold delay; PR 5, watched later by session 9,
        # is due at once and reads merged at that push: both are read in one pass, which tells session 9 and moves
        # session 1 onto the PR, and the PR's next read tells session 1.
        self.fixture("branch-o-r-feat", [])
        self.push(5, 1, "x", int(self.t) - 33 * 60)
        self.tick()
        self.t += 100
        self.fixture("pr-o-r-5", node(5, state="MERGED", sha="x"))
        self.subscribe(5, 9)
        self.tick()
        self.assertEqual(self.branch("feat"), {"pr": {"url": URL.format(5), "at": int(self.t) - 100 - 33 * 60}})
        self.assertEqual([r["request"]["conv"] for r in self.deliveries(5)], [conv(5, 9)])
        self.t += 330
        self.tick()
        self.assertEqual(sorted(r["request"]["conv"] for r in self.deliveries(5)), [conv(5, 1), conv(5, 9)])
        self.assertIn("ended", self.state(5))
        for _ in range(2):
            self.t += 330
            self.tick()
        self.assertEqual(self.reads(), [["feat"], ["5", "feat"], ["5"]], "once both are told, the PR leaves the reads")

    def test_a_pusher_promoted_into_a_pr_the_same_pass_ended_is_told_nothing(self):
        # PR 5's one watcher, session 9, declined, so the read that finds it merged ends it at once; the same pass then
        # moves session 1's push at the merged head onto it and leaves the PR due, and the PR's next read takes it out
        # of the reads again and tells session 1, added after the end, nothing.
        self.fixture("pr-o-r-5", node(5, state="MERGED", sha="x"))
        self.fixture("branch-o-r-feat", [])
        self.push(5, 1, "x", int(self.t))
        self.subscribe(5, 9)
        self.decline(5, 9)
        self.tick()
        ended = self.state(5)["ended"]
        self.assertEqual((self.reads(), self.deliveries(5), self.state(5)["due"]), ([["5", "feat"]], [], 0))
        self.t += 60
        self.tick()
        st = self.state(5)
        self.assertEqual((self.reads()[-1], self.deliveries(5), self.deliveries(5, close=True)), (["5"], [], []))
        self.assertEqual((st["ended"], "told" in st, "due" in st), (ended, False, False))

    def reopened(self, after):
        """PR 5 closed and told its watcher, session 9, which took it out of the poll set; after seconds on it reads
        open at y, and session 1 pushes y to its branch."""
        self.fixture("pr-o-r-5", node(5, state="CLOSED", sha="x"))
        self.subscribe(5, 9)
        self.tick()
        self.assertEqual(("ended" in self.state(5), "due" in self.state(5)), (True, False))
        self.fixture("pr-o-r-5", node(5, sha="y"))
        self.fixture("branch-o-r-feat", [node(5, sha="y")])
        self.t += after
        self.push(5, 1, "y", int(self.t))

    def test_a_pusher_promoted_into_a_pr_its_branch_reads_open_again_gets_no_end_notice(self):
        # The branch's read changes no end: it adds session 1 and leaves the PR due, and the PR's own open read then
        # clears the old end, its told and its closes; session 1 is told no end and closed by none.
        self.reopened(330)
        self.tick()
        self.assertEqual(self.reads(), [["5"], ["feat"]])
        self.assertEqual([r["request"]["conv"] for r in self.deliveries(5)], [conv(5, 9)], "the first end's alone")
        self.assertEqual([r["request"]["conv"] for r in self.deliveries(5, close=True)], [conv(5, 9)])
        st = self.state(5)
        self.assertEqual(([s["conv"] for s in st["subscribers"]], "ended" in st, st["due"]),
                         ([conv(5, 9), conv(5, 1)], True, 0))
        self.t += 60
        self.tick()
        st = self.state(5)
        self.assertEqual((self.reads()[-1], st["last"]["state"], [k for k in wakes.ENDS if k in st],
                          "close" in self.mine(5, 9)), (["5"], "OPEN", [], False))

    def test_a_merged_pr_its_branch_still_reads_open_keeps_its_end(self):
        # A merged PR never reopens: a branch read GitHub has not caught up on yet clears no end, as a PR read would not.
        self.fixture("pr-o-r-5", node(5, state="MERGED", sha="x"))
        self.subscribe(5, 9)
        self.tick()
        ended = {k: self.state(5)[k] for k in ("ended", "told")}
        self.fixture("branch-o-r-feat", [node(5, sha="x")])
        self.push(5, 1, "x", int(self.t))
        self.tick()
        self.assertEqual((self.reads()[-1], {k: self.state(5).get(k) for k in ended}), (["feat"], ended))

    def test_a_closed_pr_its_branch_reads_open_at_that_head_keeps_its_end_and_tells_the_pusher_nothing(self):
        # PR 5 closed and told and closed its watcher, session 9; session 1 then pushes that head, and GitHub answers
        # the branch's read open at it while the PR's own read, at its cold delay, still says closed: neither read
        # clears the end, and the PR's read takes it out of the reads and tells session 1, added after the end, nothing.
        self.fixture("pr-o-r-5", node(5, state="CLOSED", sha="x"))
        self.subscribe(5, 9)
        self.tick()
        self.fixture("branch-o-r-feat", [node(5, sha="x")])
        self.push(5, 1, "x", int(self.t))
        self.tick()
        self.t += 330
        self.tick()
        self.assertEqual((self.reads(), "due" in self.state(5)), ([["5"], ["feat"], ["5"]], False))
        for close in (False, True):
            self.assertEqual([r["request"]["conv"] for r in self.deliveries(5, close)], [conv(5, 9)])

    def test_an_end_notice_answered_unknown_is_not_told_at_a_read_that_fails_and_a_push_keeps_its_read(self):
        # PR 5's read finds it closed, and session 1's end notice goes unknown, which ends nothing and keeps it in the
        # reads; its push then asks for a read, which fails at the PR's cold delay and tells nothing: the read stands,
        # so the next pass reads the PR, open again, and clears its end.
        self.fixture("pr-o-r-5", node(5, state="CLOSED", sha="x"))
        self.subscribe(5, 1)
        self.fx.replies[conv(5, 1)] = "unknown"
        self.tick()
        self.assertEqual(([k for k in wakes.ENDS if k in self.state(5)], "due" in self.state(5)), ([], True))
        wakes.subscribe(URL.format(5), sub(5, 1, via="push", push={"sha": "y", "at": int(self.t)}), now=self.t)
        self.fixture("pr-o-r-5", node(5, sha="y"))
        (self.stubs / "gh-down-o").touch()
        del self.fx.replies[conv(5, 1)]
        self.t += 330
        self.tick()
        self.assertEqual((self.reads(), len(self.deliveries(5)), [k for k in wakes.ENDS if k in self.state(5)]),
                         ([["5"], ["5"]], 1, []))
        (self.stubs / "gh-down-o").unlink()
        read = len(self.reads())
        self.t += 330
        self.tick()
        st = self.state(5)
        self.assertEqual((self.reads()[read:], st["last"]["state"], [k for k in wakes.ENDS if k in st]),
                         ([["5"]], "OPEN", []))

    def test_an_end_notice_answered_unknown_goes_again_at_the_prs_next_read_that_finds_it_closed(self):
        # PR 5's read finds it closed and session 1's end notice goes unknown; the next pass, 60 s on, reads nothing and
        # tells nothing: the PR's next read, at its cold delay, finds it closed and tells it again, which ends the PR
        # and takes it out of the reads.
        self.fixture("pr-o-r-5", node(5, state="CLOSED", sha="x"))
        self.subscribe(5, 1)
        self.fx.replies[conv(5, 1)] = "unknown"
        self.tick()
        del self.fx.replies[conv(5, 1)]
        self.t += 60
        self.tick()
        self.assertEqual((self.reads(), len(self.deliveries(5)), "ended" in self.state(5)), ([["5"]], 1, False))
        for _ in range(3):
            self.t += 330
            self.tick()
        st = self.state(5)
        self.assertEqual((self.reads(), [r["reply"]["result"] for r in self.deliveries(5)], list(st["told"]),
                          "ended" in st, "due" in st), ([["5"], ["5"]], ["unknown", "delivered"], [conv(5, 1)], True, False))

    def test_a_merge_while_a_read_is_out_keeps_the_read_it_asked_for(self):
        # cos queue merges PR 6 while the pass's read of it, taken open just before, is out: its end goes out at the
        # next pass, not a cold delay on.
        self.fixture("pr-o-r-6", node(6))
        self.subscribe(6, 1)
        self.tick()
        self.t += 330

        def merging(keys):
            review_queue.read_now({"pr": URL.format(6)})
            return prstate.read(keys)
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertTrue(wakes.tick(self.clock, self.fx, merging))
        self.assertEqual(self.state(6)["due"], 0)
        self.fixture("pr-o-r-6", node(6, state="MERGED"))
        self.tick()
        self.assertEqual([r["request"]["conv"] for r in self.deliveries(6)], [conv(6, 1)])

    def test_a_merge_while_the_first_read_of_a_pr_due_at_once_is_out_keeps_the_read_it_asked_for(self):
        # PR 7, subscribed since the last pass, is due at 0; cos queue merges it while that first read, taken open, is
        # out, and asks for a read at 0 again: its end goes out at the next pass, not a cold delay on.
        self.fixture("pr-o-r-7", node(7))
        self.subscribe(7, 1)
        self.assertEqual(self.state(7)["due"], 0)

        def merging(keys):
            review_queue.read_now({"pr": URL.format(7)})
            return prstate.read(keys)
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertTrue(wakes.tick(self.clock, self.fx, merging))
        self.assertEqual(self.state(7)["due"], 0)
        self.fixture("pr-o-r-7", node(7, state="MERGED"))
        self.tick()
        self.assertEqual([r["request"]["conv"] for r in self.deliveries(7)], [conv(7, 1)])

    def test_a_wake_held_to_settle_gets_its_confirming_read_at_the_hot_delay(self):
        self.fixture("pr-o-r-1", node(1, **checks({"name": "unit", "conclusion": "FAILURE", "detailsUrl": ""})))
        self.subscribe(1, 1)
        self.tick()
        self.assertEqual((self.due_in(self.state(1)), self.sends(1)), (60, []))
        self.t += 60
        self.tick()
        self.t += 330
        self.tick()
        self.assertEqual(self.reads(), [["1"], ["1"], ["1"]])
        self.assertEqual([e.split("\n")[0] for e in self.sends(1)], [f"send a1/s1 WAKE ci-failed · {URL.format(1)} @ a1"])


class BaseTests(Polled, unittest.TestCase):
    """The base branch's head moving under a PR whose session holds each WAKE unacked, as a lead at work does."""

    def read(self, base, **more):
        """GitHub now shows PR 1 on base head base, its baseRefOid held at b0 as for a conflicting PR; two reads, and
        the first call subscribes its live session."""
        self.fixture("pr-o-r-1", node(1, baseRef={"target": {"oid": base}}, **more))
        if not self.state(1).get("subscribers"):
            self.subscribe(1, 1)
        for _ in range(2):
            self.t += wakes.POLL
            self.tick()

    def woken(self):
        return [e.removeprefix("send a1/s1 ").split("\n")[:2] for e in self.sends(1)]

    def test_a_conflicting_pr_wakes_once_per_base_head(self):
        for base in ("b1", "b2", "b3"):
            self.read(base, mergeable="CONFLICTING")
        self.assertEqual(self.woken(), [[f"WAKE conflict · {URL.format(1)} @ a1", f"conflict: feat conflicts with main @ {b}"]
                                        for b in ("b1", "b2", "b3")])

    def test_a_base_that_moves_without_conflict_wakes_nobody(self):
        for base in ("b1", "b2", "b3"):
            self.read(base, **checks({"name": "unit", "conclusion": "FAILURE", "detailsUrl": ""}))
        self.assertEqual(self.woken(), [[f"WAKE ci-failed · {URL.format(1)} @ a1", "failed: unit"]])
        self.assertEqual(self.state(1)["last"]["base_sha"], "b3")

    def test_a_check_github_never_started_wakes_nobody_and_a_real_failure_beside_it_still_does(self):
        scan = {"name": "scan", "status": "COMPLETED", "conclusion": "FAILURE", "detailsUrl": "",
                "annotations": {"nodes": [{"message": BILLING}]}}
        for base in ("b1", "b2"):
            self.read(base, **checks(scan))
        self.assertEqual(self.woken(), [])
        self.assertEqual(self.state(1)["last"]["checks"]["rollup"], "BLOCKED")
        for base in ("b3", "b4"):
            self.read(base, **checks(scan, {"name": "unit", "conclusion": "FAILURE", "detailsUrl": ""}))
        self.assertEqual(self.woken(), [[f"WAKE ci-failed · {URL.format(1)} @ a1", "failed: unit"]])


class Killed(BaseException):
    """A kill mid-pass: as SIGKILL ends a process, no `except Exception` of the pass stops it."""


def kill(*_):
    raise Killed


class ReplacedRunTests(Polled, unittest.TestCase):
    """A check run GitHub Actions cancelled counts only while no newer run of the same check replaced it."""

    @staticmethod
    def run_of(conclusion, start, suite, name="test", app="github-actions", workflow="W1", event="pull_request", **more):
        """A check run as GitHub's GraphQL gives it, started at second start (None: not started)."""
        return {"name": name, "status": "COMPLETED", "conclusion": conclusion, "detailsUrl": f"https://ci/{suite}/{name}",
                "startedAt": None if start is None else f"2026-01-01T00:00:{start:02}Z",
                "checkSuite": {"id": suite, "app": {"slug": app},
                               "workflowRun": {"event": event, "workflow": {"id": workflow}} if workflow else None}, **more}

    def read(self, *runs, state="FAILURE", total=None):
        """PR 1's last as a pass stores it from runs, in either order, under GitHub's own rollup state, which counts a
        replaced run."""
        got = []
        for nodes in (runs, runs[::-1]):
            pr = node(1, **checks(*nodes))
            pr["commits"]["nodes"][0]["commit"]["statusCheckRollup"].update(
                state=state, contexts={"totalCount": total or len(nodes), "nodes": list(nodes)})
            self.fixture("pr-o-r-1", pr)
            self.subscribe(1, 1)
            self.t += wakes.POLL
            self.tick()
            last = self.state(1)["last"]
            got.append((last["checks"]["rollup"], last["flags"], last["ready"], last["checks"]["pass"],
                        sorted(c["url"] for c in last["checks"]["failed"]), last["checks"]["pending"]))
        self.assertEqual(got[0], got[1], "the order GitHub lists the runs in changes nothing")
        return got[0]

    def test_a_replaced_run_reads_as_the_newest_run_does(self):
        old = self.run_of("CANCELLED", 10, "s1")
        self.assertEqual(self.read(old, self.run_of("SUCCESS", 17, "s2")), ("SUCCESS", [], True, 1, [], []))
        self.assertFalse([s for s in self.sends(1) if "WAKE" in s])
        for start, status in ((17, "IN_PROGRESS"), (None, "QUEUED")):
            self.assertEqual(self.read(old, self.run_of(None, start, "s2", status=status)),
                             ("PENDING", [], False, 0, [], ["test"]), status)
        self.assertEqual(self.read(old, self.run_of("NEUTRAL", 17, "s2")), ("SUCCESS", [], True, 1, [], []))
        for result in ("FAILURE", "CANCELLED"):
            self.assertEqual(self.read(old, self.run_of(result, 17, "s2")),
                             ("FAILURE", ["ci-failed"], False, 0, ["https://ci/s2/test"], []), result)

    def test_a_cancelled_run_nothing_replaced_reads_as_failed(self):
        old, red = self.run_of("CANCELLED", 10, "s1"), ("FAILURE", ["ci-failed"], False)
        self.assertEqual(self.read(old), (*red, 0, ["https://ci/s1/test"], []))
        for why, other in (("an older run", self.run_of("SUCCESS", 5, "s2")),
                           ("a run of the same second", self.run_of("SUCCESS", 10, "s2")),
                           ("another job", self.run_of("SUCCESS", 17, "s2", name="lint")),
                           ("another workflow", self.run_of("SUCCESS", 17, "s2", workflow="W2")),
                           ("another app", self.run_of("SUCCESS", 17, "s2", app="other")),
                           ("another event", self.run_of("SUCCESS", 17, "s2", event="push")),
                           ("a job of one name in the same workflow run", self.run_of("SUCCESS", 17, "s1")),
                           ("a skipped run, which ran nothing", self.run_of("SKIPPED", 17, "s2")),
                           ("a stale run, which GitHub gave up on", self.run_of("STALE", 17, "s2"))):
            self.assertEqual(self.read(old, other), (*red, 1, ["https://ci/s1/test"], []), why)

    def test_a_cancelled_run_of_no_workflow_is_never_replaced(self):
        for app in ("buildkite", None):
            old, new = (self.run_of(result, start, suite, app=app, workflow=None)
                        for result, start, suite in (("CANCELLED", 10, "s1"), ("SUCCESS", 17, "s2")))
            self.assertEqual(self.read(old, new), ("FAILURE", ["ci-failed"], False, 1, ["https://ci/s1/test"], []), app)

    def test_a_real_failure_beside_a_newer_passing_run_of_the_same_name_reads_as_failed(self):
        for result in ("FAILURE", "TIMED_OUT"):
            for more in ({"workflow": "W2"}, {"app": "other", "workflow": None}, {}):
                self.assertEqual(self.read(self.run_of(result, 10, "s1"), self.run_of("SUCCESS", 17, "s2", **more)),
                                 ("FAILURE", ["ci-failed"], False, 1, ["https://ci/s1/test"], []), (result, more))

    def test_a_replaced_run_hides_no_failure_beside_it_nor_one_the_read_did_not_hold(self):
        pair = self.run_of("CANCELLED", 10, "s1"), self.run_of("SUCCESS", 17, "s2")
        self.assertEqual(self.read(*pair, self.run_of("FAILURE", 12, "s1", name="lint")),
                         ("FAILURE", ["ci-failed"], False, 1, ["https://ci/s1/lint"], []))
        self.assertEqual(self.read(*pair, total=3), ("FAILURE", ["ci-failed"], False, 1, [""], []))


class CrashTests(Wakes, unittest.TestCase):
    """A pass, a cos ack or a cos decide killed mid-effect. Each effect is asked for by a field a committed write left,
    and is recorded only by a later write, so a new pass runs an effect the killed one never sent, and sends one it
    sent unrecorded at most once more."""

    def test_a_pass_killed_between_a_wakes_send_and_its_record_sends_it_once_more_and_records_it(self):
        self.subscribe(901, 1, 2)
        send = self.fx.send

        def sent_then_killed(address, text):
            send(address, text)
            raise Killed
        self.fx.send = sent_then_killed
        with self.assertRaises(Killed):
            self.observe(901)
        st = self.state(901)
        self.assertEqual((len(self.sends(901)), st["pending"]["phase"], "owner" in st, "delivered" in st),
                         (1, "offered", False, False))
        self.fx.send = send
        self.run_pass()
        self.run_pass()
        first, again = self.sends(901)
        self.assertEqual((again, first.split()[1]), (first, "a901/s1"))
        st = self.state(901)
        self.assertEqual((st["owner"], st["delivered"], st["pending"]["phase"], st["pending"]["due"]),
                         (conv(901, 1), {st["pending"]["key"]: conv(901, 1)}, "delivered", self.t + 600))

    def test_a_pass_killed_before_a_wakes_send_sends_it_at_the_next_pass(self):
        # After the offer is written, before the deliver sends it: the next pass sends it with no new read.
        self.subscribe(902, 1)
        self.fx.during = kill
        with self.assertRaises(Killed):
            self.observe(902)
        self.assertEqual((self.sends(902), self.state(902)["pending"]["phase"]), ([], "offered"))
        self.fx.during = None
        self.run_pass()
        self.assertEqual((len(self.sends(902)), self.state(902)["owner"]), (1, conv(902, 1)))

    def test_a_wake_a_killed_pass_left_unsent_goes_before_a_newer_read_supersedes_it(self):
        self.subscribe(904, 1)
        self.fx.during = kill
        with self.assertRaises(Killed):
            self.observe(904)
        self.fx.during = None
        self.observe(904, sha="bbbbbbb2")
        self.assertEqual([line.split("@ ")[1][:7] for line in self.sends(904)], ["aaaaaaa", "bbbbbbb"])

    def test_a_write_that_fails_ends_the_pass_before_another_effect(self):
        self.subscribe(905, 1)
        self.subscribe(906, 1)
        held = sqlite3.connect(str(wakes.db_path()), isolation_level=None)  # another writer, as a hook would be
        self.addCleanup(held.close)
        self.fx.during = lambda r: held.in_transaction or held.execute("BEGIN IMMEDIATE")
        read = lambda keys: ({k: pr_facts(int(k.rsplit("/", 1)[1])) for k in keys}, {})
        with mock.patch.object(wakes.write.__wrapped__, "__defaults__", (0.2, "BEGIN IMMEDIATE")), \
                self.assertRaisesRegex(wakes.Error, "database is locked"):
            wakes.tick(self.clock, self.fx, read)
        held.execute("ROLLBACK")
        self.assertEqual(len(self.fx.requests), 1, "no wake after the write that failed")

    def test_a_write_that_fails_after_a_step_that_failed_ends_the_pass(self):
        # The step's own failure costs it alone, but the write that moves its next read on finds another writer holding
        # wakes.db's lock, which ends the pass.
        self.subscribe(907, 1)
        held = sqlite3.connect(str(wakes.db_path()), isolation_level=None)
        self.addCleanup(held.close)
        real, broke = wakes.write, []

        @contextlib.contextmanager
        def write(timeout=5, begin="BEGIN IMMEDIATE"):
            if not broke:
                with real(timeout, begin) as tx:
                    yield tx
                return
            broke.clear()
            held.execute("BEGIN IMMEDIATE")
            try:
                with real(0.2, begin) as tx:
                    yield tx
            finally:
                held.execute("ROLLBACK")

        def failed(r):
            broke.append(r)
            raise RuntimeError("deliver broke")
        self.fx.during = failed
        read = lambda keys: ({k: pr_facts(907) for k in keys}, {})
        with mock.patch.object(wakes, "write", write), contextlib.redirect_stderr(io.StringIO()) as err, \
                self.assertRaisesRegex(wakes.Error, "database is locked"):
            wakes.tick(self.clock, self.fx, read)
        self.assertIn("offer_wake: RuntimeError: deliver broke", err.getvalue())

    def test_a_missed_wakes_pop_up_a_killed_pass_left_unsent_goes_before_a_green_read_clears_it(self):
        self.call_subscribe(908, sub(908, 1))  # its session gone: the wake is missed
        self.fx.popup = kill
        with self.assertRaises(Killed):
            self.observe(908)
        self.assertEqual((self.state(908)["missed"]["key"].split("/")[1], "notified" in self.state(908)),
                         ("ci-failed", False))
        del self.fx.popup
        self.observe(908, "c2", flags=())
        [pop] = self.popups(908)
        self.assertIn("needs ci-failed and no subscriber can take it", pop)
        self.assertEqual(("missed" in self.state(908), self.state(908)["notified"]), (False, {"aaaaaaa1": True}))

    def test_an_ack_question_a_killed_cos_ack_left_unshown_pops_up_10_minutes_on_once(self):
        self.subscribe(909, 1)
        self.observe(909)
        self.fx.popup = kill
        with self.assertRaises(Killed):
            wakes.ack(URL.format(909), conv(909, 1), "may I skip it?", True, fx=self.fx, now=self.t)
        del self.fx.popup
        self.assertEqual(self.state(909)["acks"][-1]["popped"], None)
        self.later(599)
        self.assertEqual(self.popups(909), [], "its cos ack may still be popping it up")
        self.later(1)
        self.later(600)
        [pop] = self.popups(909)
        self.assertIn("a909/s1 asks you: may I skip it?", pop)
        self.assertEqual(self.state(909)["acks"][-1]["popped"], True)

    def test_an_ack_question_the_pass_fails_to_pop_up_stays_owed_until_it_goes(self):
        self.subscribe(911, 1)
        self.observe(911)
        self.fx.popup = kill
        with self.assertRaises(Killed):
            wakes.ack(URL.format(911), conv(911, 1), "may I skip it?", True, fx=self.fx, now=self.t)
        del self.fx.popup
        self.fx.failing.add("--notify")
        self.later(600)
        self.assertEqual((len(self.popups(911)), self.state(911)["acks"][-1]["popped"]), (1, None))
        self.fx.failing.discard("--notify")
        self.later(60)
        self.later(60)
        self.assertEqual((len(self.popups(911)), self.state(911)["acks"][-1]["popped"]), (2, True))

    def test_a_reject_a_killed_cos_decide_left_unsent_goes_10_minutes_on_once(self):
        self.subscribe(910, 1)
        self.fx.send = kill
        with self.assertRaises(Killed):
            wakes.decide(URL.format(910), "d" * 40, "reject", "split it", fx=self.fx, now=self.t)
        del self.fx.send
        self.assertEqual(self.state(910)["decisions"][-1]["told"], None)
        self.later(599)
        self.assertEqual(self.sends(910), [], "its cos decide may still be sending it")
        self.later(1)
        self.later(600)
        [sent] = self.sends(910)
        self.assertTrue(sent.startswith(f"send a910/s1 cos decide: the human rejected {URL.format(910)} @ "
                                        "ddddddd: split it\n"), sent)
        self.assertEqual(self.state(910)["decisions"][-1]["told"], "a910/s1")

    def test_a_reject_the_pass_fails_to_send_stays_owed_until_it_goes(self):
        self.subscribe(912, 1)
        self.fx.send = kill
        with self.assertRaises(Killed):
            wakes.decide(URL.format(912), "d" * 40, "reject", "split it", fx=self.fx, now=self.t)
        del self.fx.send
        self.fx.failing.add("a912/s1")
        self.later(600)
        self.assertEqual((len(self.sends(912)), self.state(912)["decisions"][-1]["told"]), (1, None))
        self.fx.failing.discard("a912/s1")
        self.later(60)
        self.later(60)
        self.assertEqual((len(self.sends(912)), self.state(912)["decisions"][-1]["told"]), (2, "a912/s1"))

    def test_a_reject_left_unsent_whose_every_subscriber_declined_is_recorded_told_nobody(self):
        self.subscribe(914, 1)
        self.fx.send = kill
        with self.assertRaises(Killed):
            wakes.decide(URL.format(914), "d" * 40, "reject", "split it", fx=self.fx, now=self.t)
        del self.fx.send
        self.decline(914, 1)
        self.later(600)
        self.assertEqual((self.sends(914), self.state(914)["decisions"][-1]["told"],
                          list(wakes.owed(self.state(914)))), ([], "", []))

    def test_a_pass_killed_while_a_reads_logs_are_read_sends_its_wake_at_the_next_read(self):
        # Before the read is written: its doc is still due, so the next tick reads it again and wakes for it.
        self.subscribe(903, 1)
        read = lambda keys: ({k: pr_facts(903) for k in keys}, {})
        with self.assertRaises(Killed), mock.patch.object(wakes, "logs", kill):
            wakes.tick(self.clock, self.fx, read)
        self.assertEqual((self.sends(903), "last" in self.state(903), self.state(903)["due"]), ([], False, 0))
        self.assertTrue(wakes.tick(self.clock, self.fx, read))
        self.assertEqual((len(self.sends(903)), self.state(903)["owner"]), (1, conv(903, 1)))


if __name__ == "__main__":
    unittest.main()
