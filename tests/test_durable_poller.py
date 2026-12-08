import json
import os
import shutil
import subprocess
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import durable_harness
import test_land
from durable_harness import ingress, lit, wait_until
from cos.bin import prstate

GH = r'''
import json, os, sys
stub, args = os.environ["STUB"], sys.argv[1:]
if args[:2] != ["api", "graphql"]:
    sys.exit(1)
vals = dict(a.split("=", 1) for a in args[2:] if "=" in a and not a.startswith("query="))
with open(f"{stub}/gh.log", "a") as f:
    f.write(" ".join(f"{k}={v}" for k, v in sorted(vals.items())) + "\n")
if os.path.exists(f"{stub}/gh-down-{vals['o0']}"):
    sys.exit(1)
# While gh-flaky-<owner> exists, every other read of the owner fails, its first included: each first try fails and the
# retry after it reads.
if os.path.exists(f"{stub}/gh-flaky-{vals['o0']}"):
    with open(f"{stub}/gh-flaky-{vals['o0']}", "a+") as f:
        f.seek(0)
        tries = len(f.read())
        f.write("x")
    if tries % 2 == 0:
        sys.exit(1)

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
print(json.dumps({"data": data}))
'''


def url(owner, n):
    return f"https://github.com/{owner}/r/pull/{n}"


def node(owner, n, state="OPEN", sha="a1", branch="feat", **more):
    return {"state": state, "number": n, "title": f"PR {n}", "url": url(owner, n), "headRefName": branch,
            "headRefOid": sha, "baseRefName": "main", "baseRefOid": "b0", "headRepository": {"nameWithOwner": f"{owner}/r"},
            "author": {"login": "me"}, "mergeable": "MERGEABLE", "reviewDecision": None, **more}


def sub(n, sha, at):
    return {"conv": f"claude-code:conv-{n}", "address": f"me/s{n}", "worktree": f"/w/{n}", "via": "push",
            "push": {"sha": sha, "at": at}}


@unittest.skipIf(durable_harness.skip_reason(), durable_harness.skip_reason())
class PollerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.h = durable_harness.Harness()
        (cls.h.dir / "gh.py").write_text(GH)
        cls.h.stub("gh", f'exec python3 "{cls.h.dir / "gh.py"}" "$@"')
        cls.h.stub("ledger", 'cat "$LEDGER_DIR/board.json"')

    @classmethod
    def tearDownClass(cls):
        cls.h.stop()

    def fixture(self, name, data):
        (self.h.stubs / f"{name}.json").write_text(json.dumps(data))

    def send(self, obj, key, handler, arg=None, idem=None):
        return self.h.wait_completed(self.h.send(obj, key, handler, arg, idem))

    def watch(self, owner, *keys):
        for key in keys:
            self.send("Poller", owner, "add", {"key": key})
            self.addCleanup(self.send, "Poller", owner, "remove", {"key": key})

    def rows(self, target):
        return ingress.query(f"SELECT id, status, idempotency_key FROM sys_invocation WHERE target = {lit(target)}")

    def inputs(self, target):
        got = []
        for row in self.rows(target):
            entry = ingress.query(f"SELECT entry_json FROM sys_journal WHERE id = {lit(row['id'])} AND index = 0")
            payload = json.loads(entry[0]["entry_json"])["Command"]["Input"]["payload"] if entry else []
            got.append((row["idempotency_key"], json.loads(bytes(payload)) if payload else None))
        return got

    def slots(self, owner):
        return sorted(int(r["idempotency_key"].rsplit(":", 1)[1]) for r in self.rows(f"Poller/{owner}/tick")
                      if r["idempotency_key"].startswith(f"tick:{owner}:"))

    def ticked(self, owner, n):
        return len([r for r in self.rows(f"Poller/{owner}/tick") if r["status"] == "completed"]) >= n

    def test_add_starts_one_loop_and_an_empty_poller_stops_it(self):
        self.fixture("pr-loop-r-1", node("loop", 1))
        self.send("Poller", "loop", "add", {"key": url("loop", 1)})
        self.send("Poller", "loop", "start")
        self.send("Poller", "loop", "start", idem="start-again")
        wait_until(lambda: self.ticked("loop", 3))
        slots = self.slots("loop")
        self.assertEqual(slots, list(range(1, len(slots) + 1)))
        self.send("Poller", "loop", "remove", {"key": url("loop", 1)})
        wait_until(lambda: "due" not in self.h.state("Poller", "loop"))
        stopped = self.slots("loop")
        self.send("Poller", "loop", "tick", {"slot": stopped[-1]}, idem="stale")
        time.sleep(2.5)
        self.assertEqual(self.slots("loop"), stopped)
        self.watch("loop", url("loop", 1))
        wait_until(lambda: self.slots("loop")[-1] > stopped[-1] and self.ticked("loop", len(stopped) + 1))
        slots = self.slots("loop")  # one read: the loop keeps ticking
        self.assertEqual(slots, list(range(1, len(slots) + 1)))

    def test_a_tick_observes_each_pr_once_per_slot_with_its_state(self):
        prs = {1: node("obs", 1, sha="s1", mergeable="CONFLICTING"), 2: node("obs", 2, state="MERGED")}
        for n, pr in prs.items():
            self.fixture(f"pr-obs-r-{n}", pr)
        self.watch("obs", url("obs", 1), url("obs", 2))
        wait_until(lambda: len(self.inputs(f"PR/{url('obs', 1)}/observe")) >= 2
                   and self.inputs(f"PR/{url('obs', 2)}/observe"))
        for n, pr in prs.items():
            seen = self.inputs(f"PR/{url('obs', n)}/observe")
            cycles = [arg["cycle"] for _, arg in seen]
            self.assertEqual(len(set(cycles)), len(cycles))
            for idem, arg in seen:
                slot = arg["cycle"].split(":")[1]
                self.assertEqual(idem, f"observe:{url('obs', n)}:obs:{slot}")
                self.assertEqual(arg, {"facts": dict(prstate.github_facts(pr), viewer="me"), "cycle": f"obs:{slot}"})
        self.assertEqual(seen[0][1]["facts"]["state"], "MERGED")
        self.assertEqual(self.inputs(f"PR/{url('obs', 1)}/observe")[0][1]["facts"]["mergeable"], "CONFLICTING")

    def test_a_failed_read_skips_the_tick_and_keeps_the_loop(self):
        down = self.h.stubs / "gh-down-down"
        down.touch()
        self.fixture("pr-down-r-1", node("down", 1))
        self.watch("down", url("down", 1))
        wait_until(lambda: self.ticked("down", 2), timeout=30)
        self.assertEqual(self.rows(f"PR/{url('down', 1)}/observe"), [])
        self.assertGreaterEqual(self.h.log("stub/gh").count("o0=down"), 3)
        down.unlink()
        wait_until(lambda: self.rows(f"PR/{url('down', 1)}/observe"), timeout=30)

    def test_a_branch_promotes_to_the_pr_at_its_push(self):
        now = int(time.time())
        self.fixture("branch-br-r-feat", [node("br", 3, sha="s2")])
        self.fixture("pr-br-r-3", node("br", 3, sha="s2"))
        self.addCleanup(self.send, "Poller", "br", "remove", {"key": url("br", 3)})
        for s in (sub(1, "s1", now - 10), sub(2, "s2", now)):
            self.send("Branch", "br/r feat", "subscribe", {"sub": s})
        # The promote's sends can land before its own state commits, so the Branch's state is waited on too.
        wait_until(lambda: self.h.state("Poller", "br").get("keys") == [url("br", 3)]
                   and len(self.h.state("PR", url("br", 3)).get("subscribers", [])) == 2
                   and "subscribers" not in self.h.state("Branch", "br/r feat"))
        self.assertEqual(self.h.state("Branch", "br/r feat"), {"pr": {"url": url("br", 3), "at": now}})
        got = self.h.state("PR", url("br", 3))["subscribers"]
        self.assertEqual([(s["conv"][-1], s["via"], s["push"], s["status"]) for s in got],
                         [("1", "push", {"sha": "s1", "at": now - 10}, "active"),
                          ("2", "push", {"sha": "s2", "at": now}, "active")])
        promotes = self.inputs("Branch/br/r feat/promote")
        self.assertEqual({arg["url"] for _, arg in promotes}, {url("br", 3)})
        self.assertTrue(all(idem.startswith("promote:https://github.com/br/r/tree/feat:br:") for idem, _ in promotes))

    def test_a_reused_branch_promotes_to_the_new_pr_not_the_merged_one(self):
        self.fixture("pr-re-r-1", node("re", 1, state="MERGED", sha="old"))
        self.fixture("pr-re-r-2", node("re", 2, sha="new"))
        self.fixture("branch-re-r-feat", [node("re", 2, sha="new")])
        self.watch("re", url("re", 1))
        self.addCleanup(self.send, "Poller", "re", "remove", {"key": url("re", 2)})
        self.send("Branch", "re/r feat", "subscribe", {"sub": sub(1, "new", int(time.time()))})
        wait_until(lambda: url("re", 2) in self.h.state("Poller", "re").get("keys", [])
                   and "subscribers" not in self.h.state("Branch", "re/r feat") and self.h.state("PR", url("re", 2)).get("subscribers"))
        self.assertEqual([s["conv"] for s in self.h.state("PR", url("re", 2))["subscribers"]], ["claude-code:conv-1"])
        self.assertNotIn("subscribers", self.h.state("PR", url("re", 1)))
        self.assertEqual(self.h.state("Branch", "re/r feat")["pr"]["url"], url("re", 2))

    def test_a_branch_whose_pr_merged_unseen_promotes_to_the_known_pr_at_its_push(self):
        self.fixture("pr-mg-r-5", node("mg", 5, state="MERGED", sha="x"))
        self.fixture("pr-mg-r-6", node("mg", 6, state="MERGED", sha="y", branch="other"))
        self.send("Branch", "mg/r feat", "subscribe", {"sub": sub(1, "x", int(time.time()))})
        self.send("Branch", "mg/r other", "subscribe", {"sub": sub(1, "z", int(time.time()))})
        self.watch("mg", url("mg", 5), url("mg", 6))
        self.addCleanup(self.send, "Poller", "mg", "remove", {"key": "https://github.com/mg/r/tree/other"})
        wait_until(lambda: self.h.state("PR", url("mg", 5)).get("subscribers") and "subscribers" not in self.h.state("Branch", "mg/r feat"))
        wait_until(lambda: "https://github.com/mg/r/tree/feat" not in self.h.state("Poller", "mg")["keys"])
        self.assertEqual(self.h.state("Branch", "mg/r other")["subscribers"][0]["push"]["sha"], "z")
        self.assertNotIn("subscribers", self.h.state("PR", url("mg", 6)))

    def test_prune_clears_a_branch_a_week_after_its_last_push(self):
        self.send("Branch", "pr/r old", "subscribe", {"sub": sub(1, "a", 100)})
        self.send("Branch", "pr/r live", "subscribe", {"sub": sub(1, "b", int(time.time()))})
        self.addCleanup(self.send, "Poller", "pr", "remove", {"key": "https://github.com/pr/r/tree/live"})
        wait_until(lambda: len(self.h.state("Poller", "pr").get("keys", [])) == 2)
        self.send("Branch", "pr/r old", "prune")
        self.send("Branch", "pr/r live", "prune")
        self.assertEqual(self.h.state("Branch", "pr/r old"), {})
        self.assertEqual(len(self.h.state("Branch", "pr/r live")["subscribers"]), 1)
        wait_until(lambda: self.h.state("Poller", "pr").get("keys") == ["https://github.com/pr/r/tree/live"])

    def test_an_ended_pr_leaves_the_poller_and_a_push_or_a_watch_brings_it_back_reopened(self):
        pr, tree, now = url("reo", 7), "https://github.com/reo/r/tree/feat", int(time.time())
        self.fixture("pr-reo-r-7", node("reo", 7, sha="s1"))
        self.fixture("branch-reo-r-feat", [node("reo", 7, sha="s1")])
        self.addCleanup(self.send, "Poller", "reo", "remove", {"key": pr})
        self.addCleanup(self.send, "Poller", "reo", "remove", {"key": tree})
        self.send("Branch", "reo/r feat", "subscribe", {"sub": sub(1, "s1", now - 10)})
        wait_until(lambda: self.h.state("Poller", "reo").get("keys") == [pr] and self.h.state("PR", pr).get("subscribers"))
        self.fixture("pr-reo-r-7", node("reo", 7, state="CLOSED", sha="s1"))
        self.fixture("branch-reo-r-feat", [node("reo", 7, state="CLOSED", sha="s1")])
        wait_until(lambda: "ended" in self.h.state("PR", pr))
        wait_until(lambda: self.h.state("Poller", "reo").get("keys", []) == [])
        read = len(self.rows(f"PR/{pr}/observe"))
        self.fixture("pr-reo-r-7", node("reo", 7, sha="s1"))
        self.fixture("branch-reo-r-feat", [node("reo", 7, sha="s1")])
        time.sleep(3)
        self.assertEqual((len(self.rows(f"PR/{pr}/observe")), "ended" in self.h.state("PR", pr)), (read, True),
                         "a reopen with no push is not read")
        self.fixture("pr-reo-r-7", node("reo", 7, sha="s2"))
        self.fixture("branch-reo-r-feat", [node("reo", 7, sha="s2")])
        self.send("Branch", "reo/r feat", "subscribe", {"sub": sub(1, "s2", now)})
        wait_until(lambda: "ended" not in self.h.state("PR", pr) and pr in self.h.state("Poller", "reo").get("keys", []))
        self.assertEqual(self.h.state("PR", pr)["subscribers"][0]["push"], {"sha": "s2", "at": now})
        self.assertEqual(self.h.state("PR", pr)["last"]["state"], "OPEN")
        self.fixture("pr-reo-r-7", node("reo", 7, state="CLOSED", sha="s2"))
        wait_until(lambda: "ended" in self.h.state("PR", pr) and pr not in self.h.state("Poller", "reo").get("keys", []))
        self.fixture("pr-reo-r-7", node("reo", 7, sha="s2"))
        self.assertEqual(self.h.call("PR", pr, "subscribe", {"sub": sub(1, "s2", now)}), {"changed": True})
        wait_until(lambda: "ended" not in self.h.state("PR", pr) and pr in self.h.state("Poller", "reo").get("keys", []))

    def test_an_ended_pr_added_again_is_read_once_and_leaves(self):
        pr = url("again", 1)
        self.fixture("pr-again-r-1", node("again", 1, state="MERGED"))
        self.h.call("PR", pr, "subscribe", {"sub": {"conv": "claude-code:conv-1", "via": "watch"}})
        wait_until(lambda: "ended" in self.h.state("PR", pr) and self.h.state("Poller", "again").get("keys", []) == [])
        self.send("Poller", "again", "add", {"key": pr}, idem="add-again")
        wait_until(lambda: len(self.rows(f"PR/{pr}/observe")) >= 2 and self.h.state("Poller", "again").get("keys", []) == [])

    def test_promote_refuses_another_repos_pr(self):
        with self.assertRaises(ingress.Error):
            self.h.call("Branch", "o/r feat", "promote", {"url": "https://github.com/o/other/pull/1"})


BILLING = ("The job was not started because recent account payments have failed or your spending limit needs to be "
           "increased. Please check the 'Billing & plans' section in your settings")


def checks(*nodes, committed="2026-01-01T00:00:00Z"):
    state = "FAILURE" if any(n.get("conclusion") == "FAILURE" for n in nodes) else \
        "PENDING" if any(n.get("status") == "IN_PROGRESS" for n in nodes) else "SUCCESS"
    return {"commits": {"nodes": [{"commit": {"committedDate": committed, "statusCheckRollup": {
        "state": state, "contexts": {"nodes": list(nodes)}}}}]}}


@unittest.skipIf(durable_harness.skip_reason(), durable_harness.skip_reason())
class CadenceTests(unittest.TestCase):
    fixture, send, watch, rows, inputs, ticked = (PollerTests.fixture, PollerTests.send, PollerTests.watch,
                                                  PollerTests.rows, PollerTests.inputs, PollerTests.ticked)

    @classmethod
    def setUpClass(cls):
        cls.h = durable_harness.Harness({"COS_POLL_S": "60", "COS_POLL_HOT_S": "1", "COS_ACK_S": "600"})
        (cls.h.dir / "gh.py").write_text(GH)
        cls.h.stub("gh", f'exec python3 "{cls.h.dir / "gh.py"}" "$@"')
        cls.h.stub("ledger", 'cat "$LEDGER_DIR/board.json"')

    @classmethod
    def tearDownClass(cls):
        cls.h.stop()

    def ticks(self, owner):
        return len([r for r in self.rows(f"Poller/{owner}/tick") if r["status"] == "completed"])

    def test_a_pending_check_or_a_fresh_head_reads_at_the_hot_delay(self):
        now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        self.fixture("pr-run-r-1", node("run", 1, **checks({"name": "e2e", "status": "IN_PROGRESS"})))
        self.fixture("pr-new-r-1", node("new", 1, **checks({"name": "e2e", "conclusion": "SUCCESS"}, committed=now)))
        self.watch("run", url("run", 1))
        self.watch("new", url("new", 1))
        wait_until(lambda: self.ticked("run", 3) and self.ticked("new", 3), timeout=30)

    def test_an_idle_pr_reads_at_the_cold_delay(self):
        self.fixture("pr-idle-r-1", node("idle", 1, **checks({"name": "e2e", "conclusion": "SUCCESS"})))
        self.watch("idle", url("idle", 1))
        wait_until(lambda: self.ticked("idle", 1))
        time.sleep(4)
        self.assertEqual(self.ticks("idle"), 1)

    def test_a_branch_with_no_pr_reads_at_the_hot_delay_only_while_its_push_is_fresh(self):
        now = int(time.time())
        for owner, at in (("fresh", now), ("stale", now - 31 * 60)):
            self.send("Branch", f"{owner}/r feat", "subscribe", {"sub": sub(1, "a", at)})
            self.addCleanup(self.send, "Poller", owner, "remove", {"key": f"https://github.com/{owner}/r/tree/feat"})
        wait_until(lambda: self.ticked("fresh", 3) and self.ticked("stale", 1), timeout=30)
        self.assertEqual(self.ticks("stale"), 1)

    def test_a_wake_held_to_settle_gets_its_confirming_read_at_the_hot_delay(self):
        (self.h.stubs / "who-c1-1.json").write_text(json.dumps({"person": "me", "sessions": [
            {"is_me": True, "status": "online", "address": "a1/s1", "since": 1}]}))
        self.fixture("pr-cold-r-1", node("cold", 1, **checks({"name": "unit", "conclusion": "FAILURE", "detailsUrl": ""})))
        self.addCleanup(self.send, "Poller", "cold", "remove", {"key": url("cold", 1)})
        self.h.call("PR", url("cold", 1), "subscribe", {"sub": {"conv": "claude-code:c1-1", "via": "watch"}})
        wait_until(lambda: len(self.inputs(f"PR/{url('cold', 1)}/observe")) >= 2, timeout=30)
        wait_until(lambda: "WAKE ci-failed" in self.h.log("stub/reason-network"))
        self.assertEqual(self.h.log("stub/reason-network").count("WAKE ci-failed"), 1)


@unittest.skipIf(durable_harness.skip_reason(), durable_harness.skip_reason())
class BaseTests(unittest.TestCase):
    """The base branch's head moving under a PR whose session holds each WAKE unacked, as a lead at work does."""
    fixture, send, rows = PollerTests.fixture, PollerTests.send, PollerTests.rows

    @classmethod
    def setUpClass(cls):
        cls.h = durable_harness.Harness({"COS_ACK_S": "600"})
        (cls.h.dir / "gh.py").write_text(GH)
        cls.h.stub("gh", f'exec python3 "{cls.h.dir / "gh.py"}" "$@"')
        cls.h.stub("ledger", 'cat "$LEDGER_DIR/board.json"')

    @classmethod
    def tearDownClass(cls):
        cls.h.stop()

    def read(self, owner, base, **more):
        """GitHub now shows the PR on base head `base`, its baseRefOid held at b0 as for a conflicting PR, and the first
        call subscribes the owner's session: waits for a read begun after this, and for the wake it sets off."""
        self.fixture(f"pr-{owner}-r-1", node(owner, 1, baseRef={"target": {"oid": base}}, **more))
        if not self.h.state("PR", url(owner, 1)).get("subscribers"):
            (self.h.stubs / f"who-{owner}.json").write_text(json.dumps({"person": "me", "sessions": [
                {"is_me": True, "status": "online", "address": f"{owner}/s1", "since": 1}]}))
            self.addCleanup(self.send, "Poller", owner, "remove", {"key": url(owner, 1)})
            self.h.call("PR", url(owner, 1), "subscribe", {"sub": {"conv": f"claude-code:{owner}", "via": "watch"}})
        seen = len(self.rows(f"PR/{url(owner, 1)}/observe"))
        wait_until(lambda: len(self.rows(f"PR/{url(owner, 1)}/observe")) >= seen + 2)
        self.h.wait_undelayed(f"PR/{url(owner, 1)}/")

    def wakes(self, owner):
        return [text.split("\n")[:2] for to, text in durable_harness.arrived(self.h.stubs) if to == f"{owner}/s1"]

    def test_a_conflicting_pr_wakes_once_per_base_head(self):
        for base in ("b1", "b2", "b3"):
            self.read("dirty", base, mergeable="CONFLICTING")
        self.assertEqual(self.wakes("dirty"), [["WAKE conflict · PR #1 @ a1", f"conflict: feat conflicts with main @ {b}"]
                                               for b in ("b1", "b2", "b3")])

    def test_a_base_that_moves_without_conflict_wakes_nobody(self):
        for base in ("b1", "b2", "b3"):
            self.read("red", base, **checks({"name": "unit", "conclusion": "FAILURE", "detailsUrl": ""}))
        self.assertEqual(self.wakes("red"), [["WAKE ci-failed · PR #1 @ a1", "failed: unit"]])
        self.assertEqual(self.h.state("PR", url("red", 1))["last"]["base_sha"], "b3")

    def test_a_check_github_never_started_wakes_nobody_and_a_real_failure_beside_it_still_does(self):
        scan = {"name": "scan", "status": "COMPLETED", "conclusion": "FAILURE", "detailsUrl": "",
                "annotations": {"nodes": [{"message": BILLING}]}}
        for base in ("b1", "b2"):
            self.read("billing", base, **checks(scan))
        self.assertEqual(self.wakes("billing"), [])
        self.assertEqual(self.h.state("PR", url("billing", 1))["last"]["checks"]["rollup"], "BLOCKED")
        for base in ("b3", "b4"):
            self.read("billing", base, **checks(scan, {"name": "unit", "conclusion": "FAILURE", "detailsUrl": ""}))
        self.assertEqual(self.wakes("billing"), [["WAKE ci-failed · PR #1 @ a1", "failed: unit"]])


LAND = "https://github.com/0xjgv/cos/compare/main...{0}#cos-cos/{0}"


@unittest.skipIf(durable_harness.skip_reason(), durable_harness.skip_reason())
class LandReadTests(unittest.TestCase):
    """Compare keys in the poller of 0xjgv, the cos repo's owner, read by land.facts from a bare remote in the harness's
    dir that its machine.json enrolls, its ledger the worktree's own; beside them a PR of 0xjgv whose GitHub read fails
    while gh-down-0xjgv exists."""
    fixture, send, watch, rows, inputs, ticked = (PollerTests.fixture, PollerTests.send, PollerTests.watch,
                                                  PollerTests.rows, PollerTests.inputs, PollerTests.ticked)

    @classmethod
    def setUpClass(cls):
        cls.h = h = durable_harness.Harness()
        (h.dir / "gh.py").write_text(GH)
        h.stub("gh", f'exec python3 "{h.dir / "gh.py"}" "$@"')
        h.stub("ledger", f'exec {sys.executable} -c "import sys; sys.path.insert(0, {str(durable_harness.ROOT)!r}); '
                         f'from cos.ledger.cli import main; sys.exit(main())" "$@"')
        (h.dir / "gitconfig").write_text("[user]\n\tname = t\n\temail = t@t\n[commit]\n\tgpgsign = false\n"
                                         "[init]\n\tdefaultBranch = main\n")
        cls.git_env = test_land.git_env(os.environ, h.dir / "gitconfig")
        cls.remote, cls.work, cls.ledger = h.dir / "remote.git", h.dir / "work", h.dir / "state" / "cos-cos"
        cls.git(h.dir, "init", "-q", "--bare", str(cls.remote))
        cls.git(h.dir, "clone", "-q", str(cls.remote), str(cls.work))
        cls.git(cls.work, "commit", "-q", "--allow-empty", "-m", "B")
        cls.git(cls.work, "push", "-q", "origin", "HEAD:refs/heads/main")
        cls.ledger.mkdir(parents=True)
        (h.dir / "state" / "machine.json").write_text(json.dumps({"reason": "mini", "land_repos": {"0xjgv/cos": {
            "remote": f"file://{cls.remote}", "default": "main", "check": "true", "ledger": str(cls.ledger)}}}))

    @classmethod
    def tearDownClass(cls):
        cls.h.stop()

    @classmethod
    def git(cls, cwd, *args):
        return subprocess.run(["git", "-C", str(cwd), *args], env=cls.git_env, check=True, capture_output=True,
                              text=True).stdout.strip()

    def change(self, name, push=True):
        """Task name in review, its pr the compare key of branch name, pushed with one commit on main when push:
        (its key, its head)."""
        env = dict(os.environ, LEDGER_DIR=str(self.ledger), LEDGER_AS="chief")
        for args in (("new", name, f"Task {name}"), ("set", name, "state=active"),
                     ("set", name, "state=review", f"pr={LAND.format(name)}")):
            subprocess.run([self.h.bin / "ledger", *args], env=env, check=True, capture_output=True)
        self.git(self.work, "checkout", "-q", "-B", name, "origin/main")
        self.git(self.work, "commit", "-q", "--allow-empty", "-m", name)
        if push:
            self.git(self.work, "push", "-q", "origin", f"HEAD:refs/heads/{name}")
        return LAND.format(name), self.git(self.work, "rev-parse", "HEAD")

    def test_a_compare_key_is_observed_beside_a_pr_github_fails_and_an_unread_one_keeps_its_last_read(self):
        key, head = self.change("feat")
        pr = url("0xjgv", 1)
        self.fixture("pr-0xjgv-r-1", node("0xjgv", 1))
        down = self.h.stubs / "gh-down-0xjgv"
        down.touch()
        self.addCleanup(down.unlink, missing_ok=True)
        self.watch("0xjgv", key, pr)
        self.assertEqual(self.h.state("Poller", "0xjgv")["keys"], sorted([key, pr]))
        wait_until(lambda: len(self.inputs(f"PR/{key}/observe")) >= 2, timeout=30)
        for idem, arg in self.inputs(f"PR/{key}/observe"):
            slot = arg["cycle"].split(":")[1]
            self.assertEqual((idem, arg["cycle"]), (f"observe:{key}:0xjgv:{slot}", f"0xjgv:{slot}"))
            facts = arg["facts"]
            self.assertEqual(sorted(facts), sorted(prstate.FACTS))
            self.assertEqual((facts["state"], facts["sha"], facts["number"], facts["url"], facts["checks"]["rollup"]),
                             ("OPEN", head, None, key, "EXPECTED"))
        self.assertEqual(self.rows(f"PR/{pr}/observe"), [], "GitHub fails: no PR read")
        self.git(self.work, "push", "-q", "origin", ":refs/heads/feat")
        down.unlink()
        wait_until(lambda: len(self.inputs(f"PR/{pr}/observe")) >= 1, timeout=30)
        seen = len(self.rows(f"PR/{key}/observe"))
        wait_until(lambda: len(self.inputs(f"PR/{pr}/observe")) >= 3, timeout=30)
        self.assertLessEqual(len(self.rows(f"PR/{key}/observe")), seen + 1, "a read begun before the branch went")
        last = self.h.state("PR", key)["last"]
        self.assertEqual((last["state"], last["sha"], last["flags"], last["next"]), ("OPEN", head, [], "CI running"))

    def test_a_compare_key_read_open_at_a_newer_tip_after_its_merge_is_stored_and_a_pr_keeps_its_merge(self):
        # A merged PR never reopens; a compare key names its branch's tip, which moves on after a merge.
        key, head = self.change("onward")
        pr = url("0xjgv", 3)
        self.fixture("pr-0xjgv-r-3", node("0xjgv", 3, state="MERGED", sha="m1"))
        self.git(self.work, "push", "-q", "origin", f"{head}:refs/heads/main")
        self.watch("0xjgv", key, pr)
        wait_until(lambda: all("ended" in self.h.state("PR", k) for k in (key, pr))
                   and not {key, pr} & set(self.h.state("Poller", "0xjgv").get("keys", [])), timeout=30)
        merged = self.h.state("PR", key)
        self.assertEqual((merged["last"]["state"], merged["last"]["sha"]), ("MERGED", head))
        self.git(self.work, "commit", "-q", "--allow-empty", "-m", "onward again")
        self.git(self.work, "push", "-q", "origin", "HEAD:refs/heads/onward")
        newer = self.git(self.work, "rev-parse", "HEAD")
        self.fixture("pr-0xjgv-r-3", node("0xjgv", 3, sha="m2"))
        self.watch("0xjgv", key, pr)
        wait_until(lambda: any(arg["facts"]["sha"] == "m2" for _, arg in self.inputs(f"PR/{pr}/observe"))
                   and all(r["status"] == "completed" for r in self.rows(f"PR/{pr}/observe")), timeout=30)
        wait_until(lambda: self.h.state("PR", key)["last"]["sha"] == newer, timeout=30)
        self.send("PR", key, "prune", {"at": merged["ended"]["at"]})
        st = self.h.state("PR", key)
        self.assertEqual((st["last"]["state"], "ended" in st), ("OPEN", False))
        self.assertIn(key, self.h.state("Poller", "0xjgv")["keys"])
        st = self.h.state("PR", pr)
        self.assertEqual((st["last"]["state"], st["last"]["sha"], "ended" in st), ("MERGED", "m1", True))

    def test_a_batch_whose_change_keys_all_fail_is_read_again_and_one_of_branches_alone_is_not(self):
        key, _ = self.change("lost", push=False)
        pr, tree = url("0xjgv", 2), "https://github.com/trees/r/tree/feat"
        for owner in ("0xjgv", "trees"):
            down = self.h.stubs / f"gh-down-{owner}"
            down.touch()
            self.addCleanup(down.unlink, missing_ok=True)
        start = len(self.h.log("durable"))
        self.watch("0xjgv", key, pr)
        self.watch("trees", tree)
        # The PR's step and the compare key's each fail on their own, and each is tried again.
        wait_until(lambda: "RuntimeError: no change read of 1" in self.h.log("durable")[start:] and all(
            f"Related command: run [{step}]" in self.h.log("durable")[start:] for step in ("read", "land")), timeout=30)
        wait_until(lambda: self.ticked("trees", 3), timeout=30)
        trees = len([r for r in self.rows("Poller/trees/tick") if r["status"] == "completed"])
        self.assertLessEqual(self.h.log("stub/gh").count("o0=trees"), trees + 1, "a branch's unread read is no failure")
        self.assertEqual((self.rows(f"PR/{key}/observe"), self.rows(f"PR/{pr}/observe")), ([], []))

    def test_compare_keys_are_read_in_a_step_of_their_own_so_a_pr_read_keeps_its_retries(self):
        key, _ = self.change("aside")
        pr = url("0xjgv", 4)
        self.fixture("pr-0xjgv-r-4", node("0xjgv", 4))
        flaky = self.h.stubs / "gh-flaky-0xjgv"
        flaky.touch()
        self.addCleanup(flaky.unlink, missing_ok=True)
        self.watch("0xjgv", key, pr)
        wait_until(lambda: len(self.observed(pr)) >= 3, timeout=60)
        prs = self.observed(pr)
        # A tick sends the PR's observation before its land step runs, so the last slot's compare key may still be due.
        wait_until(lambda: prs[-1] in self.observed(key), timeout=30)
        self.assertEqual(prs, [s for s in self.observed(key) if prs[0] <= s <= prs[-1]],
                         "each slot that read the compare key read the PR on its retry")
        self.assertIn(("read", "land"), self.steps("0xjgv"))
        self.fixture("pr-solo-r-1", node("solo", 1))
        self.watch("solo", url("solo", 1))
        wait_until(lambda: self.ticked("solo", 2), timeout=30)
        self.assertEqual(self.steps("solo"), {("read",)}, "a batch with no compare key: one step, as before")

    def test_a_prs_observation_goes_before_the_land_step_so_a_failing_land_read_never_delays_it(self):
        # Each land read's ls-remote fails after 3 s while fail-land exists: the land step's three tries take 10 s.
        key, _ = self.change("failing")
        pr = url("0xjgv", 5)
        self.fixture("pr-0xjgv-r-5", node("0xjgv", 5))
        fail, tries = self.h.stubs / "fail-land", self.h.stubs / "land-tries"
        self.h.stub("git", f'for a; do [ "$a" = ls-remote ] && [ -e "{fail}" ] && {{ echo x >>"{tries}"; sleep 3; '
                           f'echo "fatal: offline" >&2; exit 128; }}; done; exec {shutil.which("git")} "$@"')
        self.addCleanup((self.h.bin / "git").unlink)
        fail.touch()
        self.addCleanup(fail.unlink, missing_ok=True)

        def tried():
            return len(tries.read_text().splitlines()) if tries.exists() else 0
        # The PR first: the tick its add starts reads it alone, and the next tick reads both.
        self.watch("0xjgv", pr, key)
        seen, before = {r["idempotency_key"] for r in self.rows(f"PR/{pr}/observe")}, tried()
        wait_until(lambda: {r["idempotency_key"] for r in self.rows(f"PR/{pr}/observe")} - seen, timeout=30)
        self.assertLess(tried() - before, 3, "the tick's PR observation went before its land step's last try")

    def test_a_branchs_promotion_goes_before_the_land_step_of_its_tick(self):
        key, _ = self.change("beside")
        now, pr, tree = int(time.time()), url("0xjgv", 6), "0xjgv/r promoted"
        self.fixture("branch-0xjgv-r-promoted", [node("0xjgv", 6, sha="s6", branch="promoted")])
        self.fixture("pr-0xjgv-r-6", node("0xjgv", 6, sha="s6", branch="promoted"))
        self.addCleanup(self.send, "Poller", "0xjgv", "remove", {"key": pr})
        # The compare key first, so the tick that reads the branch reads it too.
        self.watch("0xjgv", key)
        self.send("Branch", tree, "subscribe", {"sub": sub(6, "s6", now)})
        wait_until(lambda: self.rows(f"Branch/{tree}/promote"), timeout=30)
        slot = self.rows(f"Branch/{tree}/promote")[0]["idempotency_key"].rsplit(":", 1)[1]
        tick = next(r["id"] for r in self.rows("Poller/0xjgv/tick") if r["idempotency_key"] == f"tick:0xjgv:{slot}")

        def label(entry):
            """A run's step name, else a one-way call's <object>.<handler>."""
            if entry["entry_type"] == "Command: Run":
                return entry["name"]
            target = json.loads(entry["entry_json"])["Command"]["OneWayCall"]["request"]["invocation_target"]
            return "{name}.{handler}".format(**target["VirtualObject"])
        order = [label(e) for e in ingress.query(
            f"SELECT entry_type, name, entry_json FROM sys_journal WHERE id = {lit(tick)} AND entry_type IN "
            "('Command: Run', 'Command: OneWayCall') ORDER BY index") if e["name"] != "timestamp"]
        self.assertLess(order.index("Branch.promote"), order.index("land"), order)

    def observed(self, key):
        """The slots of the 0xjgv poller that sent key to PR.observe, in order."""
        return sorted(int(r["idempotency_key"].rsplit(":", 1)[1]) for r in self.rows(f"PR/{key}/observe")
                      if r["idempotency_key"].startswith(f"observe:{key}:0xjgv:"))

    def steps(self, owner):
        """Each distinct sequence of ctx.run step names, the clock's left out, that owner's completed ticks ran."""
        ids = [r["id"] for r in self.rows(f"Poller/{owner}/tick") if r["status"] == "completed"]
        return {tuple(e["name"] for e in ingress.query(
            f"SELECT name FROM sys_journal WHERE id = {lit(i)} AND entry_type = 'Command: Run' ORDER BY index")
            if e["name"] != "timestamp") for i in ids}

    def test_add_takes_a_compare_key_in_its_canonical_form_alone(self):
        key = LAND.format("canon")
        self.watch("0xjgv", key)
        self.assertIn(key, self.h.state("Poller", "0xjgv")["keys"])
        for bad in (key.replace("0xjgv", "0xJGV"), key.split("#")[0]):
            with self.subTest(bad), self.assertRaises(ingress.Error):
                self.h.call("Poller", "0xjgv", "add", {"key": bad})
        self.assertNotIn(key.split("#")[0], self.h.state("Poller", "0xjgv")["keys"])


if __name__ == "__main__":
    unittest.main()
