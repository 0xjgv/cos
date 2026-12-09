import json
import re
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import durable_harness
from durable_harness import ingress, wait_until

from cos.bin import prstate

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cos" / "bin"))
import actions  # noqa: E402
import board  # noqa: E402
import effects  # noqa: E402
import review_queue  # noqa: E402
from cos import cli  # noqa: E402

URL = "https://github.com/o/r/pull/{}"


def conv(n, k):
    return f"claude-code:c{n}-{k}"


def sub(n, k, **more):
    return {"conv": conv(n, k), "address": f"a{n}/s{k}", "worktree": f"/w/{n}/{k}", "via": "watch", "person": "me",
            "pane": f"block:{n}-{k}", "cwd": f"/w/{n}/{k}", **more}


def pr_facts(n, sha="aaaaaaa1", flags=("ci-failed",), state="OPEN", checks=None, **more):
    """PR n's facts at head sha, as the poller sends them to PR.observe, whose state carries flags: a failed unit check
    for ci-failed, a conflict, changes requested on the head, THREAD for review-threads and COMMENT for pr-comments
    unless more names its threads or comments; checks given are laid over the default. Never ready: its review is
    required."""
    failed = "ci-failed" in flags
    facts = {"state": state, "number": n, "title": "t", "url": URL.format(n), "branch": "feat", "head_repo": "o/r",
             "base": "main", "base_sha": "b" * 40, "base_oid": "b" * 40, "sha": sha,
             "mergeable": "CONFLICTING" if "conflict" in flags else "MERGEABLE", "merge_state": "BLOCKED",
             "review": "REVIEW_REQUIRED", "requested": [], "rerequest": [],
             "threads": [THREAD] if "review-threads" in flags else [], "changes_on_head": "changes-requested" in flags,
             "checks": dict({"rollup": "FAILURE" if failed else "SUCCESS", "pass": 0, "failed": [UNIT] if failed else [],
                             "pending": [], "blocked": []}, **(checks or {})),
             "updated_at": None, "committed_at": None, "merged_at": None, "merged_by": "", "diff": None,
             "comments": [COMMENT] if "pr-comments" in flags else []}
    return dict(facts, **more)


def pr_state(n, **kw):
    """The state PR.observe derives from pr_facts(n, **kw) with no last read."""
    return prstate.derive(pr_facts(n, **kw), {}, time.time())


def footer(n, nxt):
    return [f"You own this wake. Next if you don't answer: {nxt}.",
            f'Nothing to push? Answer with cos ack {URL.format(n)} "<why>"; add --ask to put a question to your human.',
            f"cos unwatch {URL.format(n)} stops these."]


def machine_json(h, **fields):
    """machine.json in the harness's state root, which the endpoint reads."""
    path = Path(h.env["COS_STATE"]) / "machine.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"reason": "mini", **fields}))


ACK_NEVER_FIRES_S = "600"


def hook_twice(h, event, n, k, **payload):
    """`cos claim-hook --harness claude-code` for one event of session c<n>-<k>, run twice at once, as a Claude chief
    whose own settings carry cos's hooks beside its --settings runs it: the two outputs, sorted."""
    body = json.dumps({"hook_event_name": event, "session_id": f"c{n}-{k}", "cwd": "/", **payload})
    procs = [subprocess.Popen(["python3", str(Path(__file__).resolve().parents[1] / "cos" / "bin" / "claim.py"),
                               "--harness", "claude-code"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                              env=h.env) for _ in range(2)]
    for p in procs:  # both get their input before either is read: they run at once
        p.stdin.write(body)
        p.stdin.close()
    return sorted(p.communicate(timeout=30)[0] for p in procs)


class Wakes:
    ACK_S, POLL_S, SETTLE_MIN, DELIVER_S = ACK_NEVER_FIRES_S, "1", "0", "10"

    @classmethod
    def setUpClass(cls):
        cls.h = durable_harness.Harness({"COS_ACK_S": cls.ACK_S, "COS_POLL_S": cls.POLL_S,
                                         "COS_SETTLE_MAX_MIN": cls.SETTLE_MIN, "COS_DELIVER_S": cls.DELIVER_S})

    @classmethod
    def tearDownClass(cls):
        cls.h.stop()

    def live(self, n, k, live=True):
        path = self.h.stubs / f"who-c{n}-{k}.json"
        if live:
            path.write_text(json.dumps({"person": "me", "sessions": [
                {"is_me": True, "status": "online", "address": f"a{n}/s{k}", "since": 1}]}))
        else:
            path.unlink(missing_ok=True)

    def flag(self, name, on=True):
        path = self.h.stubs / name
        path.touch() if on else path.unlink(missing_ok=True)
        if on:
            self.addCleanup(path.unlink, missing_ok=True)

    def subscribe(self, n, *ks, **more):
        for k in ks:
            self.live(n, k)
            self.call(n, "subscribe", {"sub": sub(n, k, **more)})

    def call(self, n, handler, arg):
        got = self.h.call("PR", URL.format(n), handler, arg)
        self.wait_undelayed(n)
        return got

    def wait_undelayed(self, n):
        self.h.wait_undelayed(f"PR/{URL.format(n)}/")

    def observe(self, n, cycle="c1", **kw):
        self.h.wait_completed(self.h.send("PR", URL.format(n), "observe", {"facts": pr_facts(n, **kw), "cycle": cycle},
                                          f"observe:{URL.format(n)}:{cycle}"))
        self.wait_undelayed(n)
        return pr_state(n, **kw)

    def owner(self, n, k):
        return self.h.state("Owner", conv(n, k)).get("prs", {}).get(URL.format(n))

    def sends(self, n):
        try:
            log = (self.h.stubs / "reason-network.log").read_text()
        except OSError:
            return []
        url = re.escape(URL.format(n)) + r"(?!\d)"
        return [e for e in re.split(r"^(?=(?:send|who) )", log, flags=re.M) if e.startswith("send ") and re.search(url, e)]

    def deliveries(self, n, close=False):
        """Each deliver request (with close, each close request) a machine's cos-actions got for PR n, with its reply
        and the time it came."""
        try:
            rows = [json.loads(line) for line in (self.h.stubs / "deliver.jsonl").read_text().splitlines()]
        except OSError:
            return []
        url = re.escape(URL.format(n)) + r"(?!\d)"
        of = lambda r: (r.get("close") or r.get("close_idle")) if close else r.get("packet")
        return [r for r in rows if re.search(url, of(r["request"]) or "")]

    def gh_posts(self, n):
        try:
            log = (self.h.stubs / "gh.log").read_text()
        except OSError:
            return []
        return [line for line in log.splitlines() if f"/pulls/{n}/requested_reviewers" in line]

    def state(self, n):
        return self.h.state("PR", URL.format(n))

    def statuses(self, n):
        return [(s["conv"][-1], s["status"], (s["offline"] or {}).get("why")) for s in self.state(n)["subscribers"]]

    def timeouts(self, n):
        return self.h.invocations(f"PR/{URL.format(n)}/timeout")

    def settled(self, n, count):
        wait_until(lambda: len([r for r in self.timeouts(n) if r["status"] == "completed"]) >= count)
        self.wait_undelayed(n)

    def put(self, n, change):
        st = self.state(n)
        change(st)
        ingress.request(ingress.admin_url() + "/services/PR/state", {"object_key": URL.format(n), "new_state": {
            k: list(json.dumps(v).encode()) for k, v in st.items()}}, method="POST", timeout=10)
        wait_until(lambda: self.state(n) == st)

    def backoff_due(self, n):
        """The time a failed or unread offer's backoff waits passes: the next read offers that wake again."""
        self.put(n, lambda st: [b.update(until=0) for b in st["backoff"]["to"].values()])

    def ack(self, n, k, reason="nothing to push", ask=False, idem=None):
        got = self.h.call("PR", URL.format(n), "ack", {"conv": conv(n, k), "reason": reason, "ask": ask}, idem)
        self.wait_undelayed(n)
        return got

    def popups(self, n):
        return [e for e in self.sends(n) if e.startswith("send --notify me ")]


@unittest.skipIf(durable_harness.skip_reason(), durable_harness.skip_reason())
class PRWakeTests(Wakes, unittest.TestCase):
    def test_the_first_subscriber_gets_one_send_naming_the_fallback(self):
        self.subscribe(101, 1, 2)
        s = self.observe(101)
        got = self.sends(101)
        self.assertEqual(len(got), 1)
        lines = got[0].rstrip("\n").split("\n")
        self.assertTrue(lines[0].startswith("send a101/s1 WAKE ci-failed · PR #101 @ aaaaaaa"), lines[0])
        self.assertEqual(lines[-3:], footer(101, "a101/s2"))
        self.assertLess(len(lines[-2].split()), 25)
        st = self.state(101)
        self.assertEqual((st["owner"], st["delivered"], st["pending"]["to"]),
                         (conv(101, 1), {s["wake_key"]: conv(101, 1)}, conv(101, 1)))
        self.assertEqual(st["pending"]["key"], s["wake_key"])
        # the delayed send reaches sys_invocation a few ms after PR.observe completes
        wait_until(lambda: len(self.timeouts(101)) >= 1)
        self.assertEqual(len(self.timeouts(101)), 1)
        self.observe(101, "c2")
        self.assertEqual(len(self.sends(101)), 1)
        self.assertEqual(len(self.timeouts(101)), 1)

    def test_a_new_wake_key_goes_to_the_same_owner(self):
        self.subscribe(102, 1, 2)
        self.observe(102)
        self.observe(102, "c2", sha="bbbbbbb2")
        got = self.sends(102)
        self.assertEqual([e.split()[1] for e in got], ["a102/s1", "a102/s1"])
        self.assertEqual(self.state(102)["owner"], conv(102, 1))

    def test_a_run_that_fails_again_at_one_head_wakes_again_and_a_read_of_the_same_run_does_not(self):
        first, again = ({"failed": [{"name": "unit", "url": f"https://ci.example/unit/{run}"}]} for run in (100, 101))
        self.subscribe(106, 1)
        s = self.observe(106, checks=first)
        self.observe(106, "c2", checks=first)
        self.assertEqual((len(self.sends(106)), self.state(106)["delivered"]), (1, {s["wake_key"]: conv(106, 1)}),
                         "the same failed run, read again")
        self.observe(106, "c3", flags=(), checks={"rollup": "PENDING", "pending": ["unit"]})  # it runs again
        new = self.observe(106, "c4", checks=again)
        got = self.sends(106)
        self.assertEqual([e.split()[1] for e in got], ["a106/s1", "a106/s1"], "it failed again: a new wake")
        self.assertIn("\nfailed: unit https://ci.example/unit/101\n", got[1])
        self.assertEqual(self.state(106)["delivered"], {s["wake_key"]: conv(106, 1), new["wake_key"]: conv(106, 1)})
        self.observe(106, "c5", checks=again)
        self.assertEqual(len(self.sends(106)), 2)

    def test_a_wake_an_earlier_build_delivered_is_not_sent_again_until_its_run_fails_again(self):
        first, again = ({"failed": [{"name": "unit", "url": f"https://ci.example/unit/{run}"}]} for run in (100, 101))
        old = "aaaaaaa1/ci-failed/"
        self.subscribe(107, 1)
        s = self.observe(107, checks=first)
        self.assertNotEqual(s["wake_key"], old)
        # As an earlier build left a failed PR: its wake delivered, pending, and its last read, all under its key.
        self.put(107, lambda st: (st["last"].update(wake_key=old), st["pending"].update(key=old),
                                  st["wake"].update(key=old), st.update(delivered={old: conv(107, 1)})))
        for cycle in ("c2", "c3"):
            self.observe(107, cycle, checks=first)
            st = self.state(107)
            self.assertEqual((len(self.sends(107)), st["last"]["wake_key"], st["delivered"], st["pending"]["key"]),
                             (1, old, {old: conv(107, 1)}, old), "the upgrade's reads: the same state, no wake again")
        new = self.observe(107, "c4", checks=again)
        st = self.state(107)
        self.assertEqual((len(self.sends(107)), st["last"]["wake_key"], st["delivered"]),
                         (2, new["wake_key"], {old: conv(107, 1), new["wake_key"]: conv(107, 1)}))

    def test_a_failed_send_marks_offline_and_the_second_gets_it(self):
        self.subscribe(103, 1, 2)
        self.flag("fail-a103_s1")
        self.observe(103)
        self.assertEqual([e.split()[1] for e in self.sends(103)], ["a103/s1", "a103/s2"])
        self.assertEqual(self.statuses(103), [("1", "offline", "deliver failed"), ("2", "active", None)])
        self.assertEqual(self.state(103)["owner"], conv(103, 2))
        self.assertIn("Next if you don't answer: none.", self.sends(103)[1])

    def test_observe_derives_as_a_live_read_does_from_the_same_facts_last_read_and_wait(self):
        # A head first read with no checks an hour ago, then closed at another head: past its grace, ready, as cos
        # board --live derives it from the same last read and wait (change.read is prstate.derive on prstate.states'
        # facts, from prstate.prior of the two).
        facts = pr_facts(191, flags=(), review="APPROVED", checks={"rollup": "NONE"})
        since = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 3600))
        last = dict(prstate.derive(dict(facts, state="CLOSED", sha="bbbbbbb2"), {}, time.time() - 60), read_at=since)
        wait = {"sha": facts["sha"], "no_checks_since": since}
        self.put(191, lambda st: st.update(last=last, no_checks=wait))
        self.h.wait_completed(self.h.send("PR", URL.format(191), "observe", {"facts": facts, "cycle": "c1"},
                                          f"observe:{URL.format(191)}:c1"))
        stored, live = self.state(191)["last"], prstate.derive(facts, prstate.prior(last, wait), time.time())
        self.assertEqual({k: stored[k] for k in ("flags", "ready", "next", "wake_key", "no_checks_since")},
                         {k: live[k] for k in ("flags", "ready", "next", "wake_key", "no_checks_since")})
        self.assertEqual((stored["ready"], stored["no_checks_since"]), (True, since))

    def test_a_heads_no_checks_wait_lives_in_its_own_key_across_merged_and_closed_reads(self):
        # The key holds the open head's wait: a closed read of any head leaves it, an open read of that head resumes
        # it, one with checks ends it and a new head starts its own.
        none = {"flags": (), "review": "APPROVED", "checks": {"rollup": "NONE"}}
        hour_ago = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 3600))
        self.observe(195, "c1", **none)
        self.assertEqual(self.state(195)["no_checks"]["sha"], "aaaaaaa1")
        self.put(195, lambda st: st["no_checks"].update(no_checks_since=hour_ago))
        self.observe(195, "c2", state="CLOSED", sha="bbbbbbb2", **none)
        st = self.state(195)
        self.assertEqual((st["no_checks"], st["last"]["state"]), ({"sha": "aaaaaaa1", "no_checks_since": hour_ago}, "CLOSED"))
        self.assertNotIn("no_checks_since", st["last"])
        self.observe(195, "c3", **none)
        st = self.state(195)
        self.assertEqual((st["last"]["ready"], st["last"]["no_checks_since"], st["no_checks"]["no_checks_since"]),
                         (True, hour_ago, hour_ago), "reopened at its head: the wait resumes")
        self.observe(195, "c4", flags=(), review="APPROVED")
        self.assertNotIn("no_checks", self.state(195), "an open read with checks ends it")
        self.observe(195, "c5", **none)
        self.assertNotEqual(self.state(195)["no_checks"]["no_checks_since"], hour_ago, "a wait starts over")
        self.put(195, lambda st: st.update(no_checks={"sha": "aaaaaaa1", "no_checks_since": hour_ago}))
        self.observe(195, "c6", sha="ccccccc3", **none)
        st = self.state(195)
        self.assertEqual((st["no_checks"]["sha"], st["last"]["ready"]), ("ccccccc3", False), "a new head waits anew")
        self.assertNotEqual(st["no_checks"]["no_checks_since"], hour_ago)

    def test_a_wait_resumes_whatever_the_last_read_holds(self):
        # An earlier build's lifecycle-only last read (no sha), or none: the key's wait at the open head is its own.
        none = {"flags": (), "review": "APPROVED", "checks": {"rollup": "NONE"}}
        hour_ago = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 3600))
        for n, last in ((196, {"url": URL.format(196), "state": "OPEN", "read_at": hour_ago}), (197, None)):
            wait = {"sha": "aaaaaaa1", "no_checks_since": hour_ago}
            self.put(n, lambda st: st.update(no_checks=wait, **({"last": last} if last else {})))
            self.observe(n, "c1", **none)
            st = self.state(n)
            self.assertEqual((st["last"]["ready"], st["last"]["no_checks_since"], st["no_checks"]), (True, hour_ago, wait))

    def test_a_read_that_is_not_merged_after_a_merged_one_keeps_it_and_one_after_a_closed_one_reopens(self):
        # A merged PR never reopens: an open read stored after its merged read was taken before the merge, so last, its
        # read_at and the wait stay, as cos board --live shows them (prstate.superseded). After a closed read it is
        # the PR reopened at its head, and the wait resumes.
        none = {"flags": (), "review": "APPROVED", "checks": {"rollup": "NONE"}}
        hour_ago = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 3600))
        merged = dict(prstate.derive(pr_facts(198, state="MERGED", flags=()), {}, time.time() - 3600), read_at=hour_ago)
        wait = {"sha": "aaaaaaa1", "no_checks_since": hour_ago}
        self.put(198, lambda st: st.update(last=merged, no_checks=wait))
        self.observe(198, "c1", **none)
        st = self.state(198)
        self.assertEqual((st["last"], st["no_checks"]), (merged, wait))
        self.put(198, lambda st: st.update(last=dict(merged, state="CLOSED")))
        self.observe(198, "c2", **none)
        st = self.state(198)
        self.assertEqual((st["last"]["state"], st["last"]["ready"], st["last"]["no_checks_since"]), ("OPEN", True, hour_ago))

    def test_a_derived_field_the_facts_carry_derives_nothing(self):
        # Only facts reach derive: an old no_checks_since on an open head with checks starts no wait, so the next read
        # with none waits its grace from that read; a flags_since with no flags is kept nowhere. Who read it is kept.
        hour_ago = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 3600))
        self.observe(199, "c1", flags=(), review="APPROVED", no_checks_since=hour_ago, flags_since=hour_ago, ready=False,
                     viewer="me")
        st = self.state(199)
        self.assertNotIn("no_checks", st)
        self.assertEqual(([k for k in ("no_checks_since", "flags_since") if k in st["last"]], st["last"]["ready"],
                          st["last"]["viewer"]), ([], True, "me"))
        self.observe(199, "c2", flags=(), review="APPROVED", checks={"rollup": "NONE"})
        st = self.state(199)
        self.assertEqual((st["last"]["ready"], st["no_checks"]["no_checks_since"] != hour_ago), (False, True))

    def test_the_last_read_keeps_when_its_heads_flags_began_until_a_new_head(self):
        self.observe(190)
        self.assertRegex(self.state(190)["last"]["flags_since"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        self.put(190, lambda st: st["last"].update(flags_since="2026-01-01T00:00:00Z"))
        self.observe(190, "c2")
        self.assertEqual(self.state(190)["last"]["flags_since"], "2026-01-01T00:00:00Z", "the same head")
        self.observe(190, "c3", sha="bbbbbbb2")
        self.assertNotEqual(self.state(190)["last"]["flags_since"], "2026-01-01T00:00:00Z", "a new head")
        self.observe(190, "c4", sha="bbbbbbb2", flags=())
        self.assertNotIn("flags_since", self.state(190)["last"], "no flags")

    def test_a_failed_who_read_changes_nothing(self):
        self.subscribe(104, 1, 2)
        self.flag("who-down")
        self.observe(104)
        st = self.state(104)
        self.assertEqual(self.sends(104), [])
        self.assertEqual([k for k in ("owner", "delivered", "pending", "missed", "notified") if k in st], [])
        self.assertEqual(self.statuses(104), [("1", "active", None), ("2", "active", None)])
        self.flag("who-down", False)
        self.backoff_due(104)
        self.observe(104, "c2")
        self.assertEqual(len(self.sends(104)), 1)

    def test_a_stale_push_does_not_ack(self):
        self.subscribe(123, 1, push={"sha": "c9", "at": 9})
        self.observe(123)
        self.call(123, "subscribe", {"sub": sub(123, 1, push={"sha": "c1", "at": 1})})
        self.assertIn("pending", self.state(123))

    def test_a_ledger_subscribe_adds_a_missing_entry_and_changes_no_existing_one(self):
        self.subscribe(126, 1)
        before = self.state(126)["subscribers"]
        late = sub(126, 1, via="ledger", person="other", pane="block:old", cwd="/old", address="")
        self.assertEqual(self.call(126, "subscribe", {"sub": late}), {"changed": False})
        self.assertEqual(self.state(126)["subscribers"], before, "the watchdog's late read never moves a live session")
        self.assertEqual(self.call(126, "subscribe", {"sub": sub(126, 2, via="ledger")}), {"changed": True})
        self.assertEqual([(s["conv"], s["via"]) for s in self.state(126)["subscribers"]],
                         [(conv(126, 1), "watch"), (conv(126, 2), "ledger")])

    def test_facts_it_cannot_derive_a_state_from_fail_terminally_and_hold_nothing_up(self):
        facts = pr_facts(124)
        for arg in ({"facts": {k: v for k, v in facts.items() if k != "checks"}, "cycle": "c1"},
                    {"facts": dict(facts, checks="none"), "cycle": "c1"},
                    {"facts": dict(facts, state=None), "cycle": "c1"}, {"facts": dict(facts, state="DRAFT"), "cycle": "c1"},
                    {"facts": dict(facts, sha=None), "cycle": "c1"}, {"facts": dict(facts, sha=""), "cycle": "c1"},
                    {"s": pr_state(124), "cycle": "c1"}):  # an earlier build's derived state: the next tick resends
            with self.subTest(arg=arg), self.assertRaises(durable_harness.ingress.Error):
                self.call(124, "observe", arg)
        self.assertNotIn("last", self.state(124))
        self.observe(124)
        self.assertEqual(self.state(124)["last"]["flags"], ["ci-failed"])
        # A read with no head after a good one: last, its read_at and the head's no-checks wait stay as they were.
        self.observe(124, "c2", flags=(), checks={"rollup": "NONE"})
        before = self.state(124)
        self.assertEqual(before["no_checks"]["sha"], "aaaaaaa1")
        with self.assertRaises(durable_harness.ingress.Error):
            self.call(124, "observe", {"facts": pr_facts(124, sha="", flags=(), checks={"rollup": "NONE"}), "cycle": "c3"})
        after = self.state(124)
        self.assertEqual({k: after.get(k) for k in ("last", "no_checks")}, {k: before[k] for k in ("last", "no_checks")})

    def test_an_old_queue_pages_read_after_a_merge_fails_in_restate_and_writes_nothing(self):
        # A cos queue --serve page started before this release sends its read right after a merge as main fa4ae273's
        # review_queue.read_now does: an earlier build's derived state, fire and forget. Restate records the
        # invocation as failed, naming the shape PR.observe takes; the object keeps its last read, its read_at and the
        # head's no-checks wait, so the end notice waits for the Poller's next read.
        key, sha = URL.format(127), "aaaaaaa1"
        hour_ago = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 3600))
        self.observe(127, flags=(), review="APPROVED", checks={"rollup": "NONE"})
        # Read an hour ago: a write now, even of the same read, stamps another read_at.
        self.put(127, lambda st: (st["last"].update(read_at=hour_ago), st["no_checks"].update(no_checks_since=hour_ago)))
        before = self.state(127)
        self.assertEqual((before["last"]["state"], before["last"]["read_at"], before["no_checks"]),
                         ("OPEN", hour_ago, {"sha": sha, "no_checks_since": hour_ago}))
        old = {"s": pr_state(127, state="MERGED", flags=(), review="APPROVED"), "cycle": f"queue:{sha}"}
        sent = ingress.send("PR", key, "observe", old, idem=f"observe:{key}:queue:{sha}")
        done = self.h.wait_completed(sent)
        self.assertEqual(done["completion_result"], "failure")
        self.assertIn(f"PR.observe: {key}: ", done["completion_failure"])
        self.assertIn(" is not {facts, cycle} with a change's facts", done["completion_failure"])
        self.wait_undelayed(127)
        self.assertEqual(self.state(127), before)

    def test_a_subscriber_its_machine_cannot_reach_or_resume_is_offline(self):
        self.subscribe(110, 1)
        self.live(110, 1, live=False)
        self.observe(110)
        self.assertEqual(self.statuses(110), [("1", "offline", "deliver failed")])
        self.assertEqual([e.split()[1] for e in self.sends(110)], ["--notify"])
        self.assertIn("missed", self.state(110))

    def test_the_first_subscriber_back_gets_the_missed_packet(self):
        self.subscribe(111, 1, 2)
        self.live(111, 1, live=False)
        self.live(111, 2, live=False)
        s = self.observe(111)
        self.assertEqual(self.statuses(111), [("1", "offline", "deliver failed"), ("2", "offline", "deliver failed")])
        self.assertEqual(len(self.sends(111)), 1)
        pop = self.sends(111)[0]
        self.assertLess(pop.index("c111-1"), pop.index("c111-2"))
        self.live(111, 2)
        self.call(111, "subscribe", {"sub": sub(111, 2, push={"sha": "aaaaaaa1", "at": 9})})
        got = self.sends(111)
        self.assertEqual([e.split()[1] for e in got], ["--notify", "a111/s2"])
        self.assertIn("WAKE ci-failed", got[1])
        st = self.state(111)
        self.assertEqual((st["owner"], "missed" in st, st["delivered"][s["wake_key"]]), (conv(111, 2), False, conv(111, 2)))
        self.assertEqual(self.statuses(111), [("1", "offline", "deliver failed"), ("2", "active", None)])

    def test_a_subscriber_seen_live_returns_without_taking_over(self):
        self.subscribe(112, 1, 2)
        self.live(112, 1, live=False)
        self.subscribe(112, 3)
        self.live(112, 2, live=False)
        self.observe(112)
        self.assertEqual(self.statuses(112), [("1", "offline", "deliver failed"), ("2", "offline", "deliver failed"), ("3", "active", None)])
        self.assertEqual(self.state(112)["owner"], conv(112, 3))
        self.live(112, 1)
        self.observe(112, "c2", sha="bbbbbbb2")
        self.assertEqual(self.statuses(112), [("1", "offline", "deliver failed"), ("2", "offline", "deliver failed"), ("3", "active", None)])
        self.assertEqual([e.split()[1] for e in self.sends(112)], ["a112/s3", "a112/s3"])
        self.assertEqual(self.state(112)["owner"], conv(112, 3))

    def test_an_offline_entry_is_revived_when_the_walk_reaches_it(self):
        self.subscribe(134, 1, 2)
        self.live(134, 1, live=False)
        self.observe(134)
        self.assertEqual(self.statuses(134), [("1", "offline", "deliver failed"), ("2", "active", None)])
        self.live(134, 1)
        self.call(134, "decline", {"conv": conv(134, 2)})
        self.observe(134, "c2", sha="bbbbbbb2")
        self.assertEqual(self.statuses(134), [("1", "active", None), ("2", "declined", None)])
        self.assertEqual([e.split()[1] for e in self.sends(134)], ["a134/s2", "a134/s1"])
        self.assertEqual(self.state(134)["owner"], conv(134, 1))

    def test_an_ended_pr_tells_each_non_declined_subscriber_once(self):
        self.subscribe(113, 1, 2, 3)
        self.h.wait_completed(self.h.send("PR", URL.format(113), "decline", {"conv": conv(113, 2)}))
        self.wait_undelayed(113)
        wait_until(lambda: URL.format(113) in self.h.state("Poller", "o").get("keys", []))
        self.observe(113, state="MERGED", flags=())
        got = self.sends(113)
        self.assertEqual(sorted(e.split()[1] for e in got), ["a113/s1", "a113/s3"])
        want = f"o/r#113 {URL.format(113)} merged; nothing more comes for it. Carry on with what waited on it, if anything."
        self.assertEqual([e.split(" ", 2)[2].strip() for e in got], [f"cos: {want}"] * 2)
        st = self.state(113)
        self.assertEqual(sorted(st["told"]), [conv(113, 1), conv(113, 3)])
        self.assertIn("at", st["ended"])
        wait_until(lambda: URL.format(113) not in self.h.state("Poller", "o")["keys"])
        self.assertEqual([r["status"] for r in self.h.invocations(f"PR/{URL.format(113)}/prune")], ["scheduled"])
        self.observe(113, "c2", state="MERGED", flags=())
        self.assertEqual(len(self.sends(113)), 2)
        self.assertEqual([r["status"] for r in self.h.invocations(f"PR/{URL.format(113)}/prune")], ["scheduled"])
        # A merged PR never reopens: an open read taken before the merge that lands after it (a poll racing cos
        # queue's read) changes nothing.
        self.observe(113, "c3")
        self.assertEqual((self.state(113)["last"]["state"], sorted(self.state(113)["told"]), len(self.sends(113))),
                         ("MERGED", [conv(113, 1), conv(113, 3)], 2))

    def test_a_late_end_report_after_the_pr_reopened_ends_nothing(self):
        self.subscribe(293, 1)
        self.flag("slow-a293_s1")
        url = URL.format(293)
        self.h.send("PR", url, "observe", {"facts": pr_facts(293, state="CLOSED", flags=()), "cycle": "c1"},
                    f"observe:{url}:c1")
        wait_until(lambda: "telling" in self.state(293) and self.sends(293))
        self.observe(293, "c2")
        st = self.state(293)
        self.assertEqual([k for k in ("ended", "told", "telling") if k in st], [])
        self.assertEqual(self.h.invocations(f"PR/{url}/prune"), [])
        self.assertEqual(st["owner"], conv(293, 1), "the reopened PR wakes its subscriber")

    def test_a_reviewer_past_the_head_is_re_requested_once_per_head(self):
        self.subscribe(130, 1)
        self.observe(130, flags=(), rerequest=["alice", "bob"])
        self.observe(130, "c2", flags=(), rerequest=["alice", "bob"])
        self.observe(130, "c3", sha="aaaaaaa2", flags=("review-threads",), rerequest=["alice"])
        post = "api -X POST repos/o/r/pulls/130/requested_reviewers"
        self.assertEqual(self.gh_posts(130), [f"{post} -f reviewers[]=alice -f reviewers[]=bob",
                                              f"{post} -f reviewers[]=alice"])
        self.assertEqual(self.owner(130, 1)["rerequested"], {"bob": "aaaaaaa1", "alice": "aaaaaaa2"})
        self.assertNotIn("rerequested", self.state(130))

    def test_a_failed_re_request_pops_up_once_and_is_not_retried_at_that_head(self):
        self.subscribe(131, 1)
        self.flag("gh-down")
        self.observe(131, flags=(), rerequest=["alice"])
        tried = len(self.gh_posts(131))
        self.observe(131, "c2", flags=(), rerequest=["alice"])
        popups = [e for e in self.sends(131) if e.startswith("send --notify me ")]
        self.assertEqual(len(popups), 1)
        self.assertIn("re-requesting review from alice", popups[0])
        self.assertGreater(tried, 0)
        self.assertEqual(len(self.gh_posts(131)), tried)

    def test_a_pr_with_no_flags_sends_nothing(self):
        self.subscribe(116, 1)
        self.observe(116, flags=())
        self.assertEqual(self.sends(116), [])

    def test_prune_clears_an_ended_pr_at_its_own_end_and_keeps_a_live_one(self):
        self.subscribe(117, 1)
        self.subscribe(118, 1)
        self.observe(117, state="MERGED", flags=())
        wait_until(lambda: URL.format(118) in (keys := self.h.state("Poller", "o").get("keys", []))
                   and URL.format(117) not in keys)
        at = self.state(117)["ended"]["at"]
        self.h.wait_completed(self.h.send("PR", URL.format(117), "prune", {"at": "2026-01-01T00:00:00Z"}))
        self.wait_undelayed(117)
        self.assertEqual(self.state(117)["ended"], {"at": at})
        for n in (117, 118):
            self.h.wait_completed(self.h.send("PR", URL.format(n), "prune", {"at": at}))
        self.assertEqual(self.state(117), {})
        self.assertIn("subscribers", self.state(118))
        self.assertIn(URL.format(118), self.h.state("Poller", "o")["keys"])

    def test_a_reopened_pr_wakes_again_for_the_same_state(self):
        self.subscribe(119, 1)
        self.observe(119)
        self.observe(119, "c2", state="CLOSED", flags=())
        self.assertIn("ended", self.state(119))
        self.observe(119, "c3")
        st = self.state(119)
        self.assertEqual([k for k in ("ended", "told") if k in st], [])
        self.assertEqual([e.split()[1] for e in self.sends(119)], ["a119/s1", "a119/s1", "a119/s1"])
        self.assertTrue(self.sends(119)[2].split(" ", 2)[2].startswith("WAKE ci-failed"))



@unittest.skipIf(durable_harness.skip_reason(), durable_harness.skip_reason())
class BackoffTests(Wakes, unittest.TestCase):
    """A target that cannot be reached gets the same wake again at a doubling delay from COS_POLL_HOT_S (60 here)."""
    POLL_S, DELIVER_S = "3600", "2"

    def unread(self, n, k):
        path = self.h.stubs / f"reply-c{n}-{k}"
        path.write_text("unknown")
        self.addCleanup(path.unlink, missing_ok=True)
        return path

    def backoff(self, n, k):
        return ((self.state(n).get("backoff") or {}).get("to") or {}).get(conv(n, k))

    def due_now(self, pr, k, **more):
        self.put(pr, lambda st: st["backoff"]["to"][conv(pr, k)].update(until=0, **more))

    def test_an_unreachable_target_is_offered_the_wake_again_only_at_its_doubling_backoff(self):
        self.subscribe(501, 1)
        self.live(501, 1, live=False)
        s = self.observe(501)
        for c in range(2, 6):
            self.observe(501, f"c{c}")
        self.assertEqual(len(self.deliveries(501)), 1)
        self.assertEqual(self.state(501)["backoff"]["key"], s["wake_key"])
        got = self.backoff(501, 1)
        self.assertEqual(got["n"], 1)
        self.assertAlmostEqual(got["until"] - time.time(), 60, delta=15)
        self.due_now(501, 1)
        self.observe(501, "c6")
        self.observe(501, "c7")
        self.assertEqual(len(self.deliveries(501)), 2)
        got = self.backoff(501, 1)
        self.assertEqual(got["n"], 2)
        self.assertAlmostEqual(got["until"] - time.time(), 120, delta=15)
        self.due_now(501, 1, n=9)
        self.observe(501, "c8")
        self.assertAlmostEqual(self.backoff(501, 1)["until"] - time.time(), 3600, delta=15)
        self.assertEqual(len(self.popups(501)), 1, "the human hears of the head once")

    def test_an_unread_target_is_not_skipped_for_the_next_subscriber(self):
        self.subscribe(502, 1, 2)
        self.unread(502, 1)
        self.observe(502)
        self.observe(502, "c2")
        self.assertEqual([r["request"]["conv"] for r in self.deliveries(502)], [conv(502, 1)])
        self.assertNotIn("owner", self.state(502))

    def test_the_backoff_resets_when_the_session_shows_up_live(self):
        self.subscribe(503, 1)
        reply = self.unread(503, 1)
        self.observe(503)
        self.assertIsNotNone(self.backoff(503, 1))
        reply.unlink()
        self.call(503, "session", {"conv": conv(503, 1), "live": True, "person": "me", "pane": "block:503-1",
                                   "cwd": "/w/503/1"})
        self.assertIsNone(self.backoff(503, 1))
        self.observe(503, "c2")
        self.assertEqual(len(self.deliveries(503)), 2)
        self.assertEqual(self.state(503)["owner"], conv(503, 1))

    def test_the_backoff_resets_on_a_push(self):
        self.subscribe(504, 1)
        reply = self.unread(504, 1)
        self.observe(504)
        reply.unlink()
        self.call(504, "subscribe", {"sub": sub(504, 1, push={"sha": "aaaaaaa1", "at": 9})})
        self.assertIsNone(self.backoff(504, 1))
        self.observe(504, "c2")
        self.assertEqual(len(self.deliveries(504)), 2)

    def test_a_new_wake_key_is_offered_at_once(self):
        self.subscribe(505, 1)
        self.live(505, 1, live=False)
        self.observe(505)
        self.observe(505, "c2", sha="bbbbbbb2")
        self.assertEqual(len(self.deliveries(505)), 2)
        self.assertEqual(self.state(505)["backoff"]["key"], pr_state(505, sha="bbbbbbb2")["wake_key"])
        self.observe(505, "c3", flags=())
        self.assertNotIn("backoff", self.state(505))

    def test_a_failed_target_backed_off_does_not_hold_the_wake_from_one_back_live(self):
        self.subscribe(507, 1, 2)
        self.live(507, 1, live=False)
        reply = self.unread(507, 2)
        self.observe(507)
        self.assertEqual([r["request"]["conv"] for r in self.deliveries(507)], [conv(507, 1), conv(507, 2)])
        reply.unlink()
        self.call(507, "session", {"conv": conv(507, 2), "live": True, "person": "me", "pane": "block:507-2",
                                   "cwd": "/w/507/2"})
        self.observe(507, "c2")
        self.assertEqual([r["request"]["conv"] for r in self.deliveries(507)], [conv(507, 1), conv(507, 2), conv(507, 2)])
        self.assertEqual(self.state(507)["owner"], conv(507, 2))

    def test_a_handoff_skips_a_failed_target_still_backed_off(self):
        self.subscribe(508, 1, 2)
        self.live(508, 1, live=False)
        self.live(508, 2, live=False)
        self.observe(508)
        self.call(508, "subscribe", {"sub": sub(508, 1, via="push", push={"sha": "aaaaaaa1", "at": 9})})
        self.assertEqual([r["request"]["conv"] for r in self.deliveries(508)], [conv(508, 1), conv(508, 2), conv(508, 1)])
        self.assertIn("missed", self.state(508))

    def test_a_wake_key_back_after_another_starts_its_backoff_over(self):
        self.subscribe(509, 1)
        self.live(509, 1, live=False)
        s = self.observe(509)
        other = pr_state(509, sha="bbbbbbb2")
        self.put(509, lambda st: st.update(delivered={other["wake_key"]: conv(509, 1)}))
        self.observe(509, "c2", sha="bbbbbbb2")
        self.assertNotIn("backoff", self.state(509))
        self.observe(509, "c3")
        self.assertEqual(len(self.deliveries(509)), 2)
        self.assertEqual(self.state(509)["backoff"]["key"], s["wake_key"])

    def test_a_failed_pop_up_is_tried_again_at_the_next_read_with_no_offer(self):
        self.subscribe(510, 1)
        self.live(510, 1, live=False)
        self.flag("fail---notify")
        self.observe(510)
        self.assertNotIn("notified", self.state(510))
        self.flag("fail---notify", False)
        self.observe(510, "c2")
        self.assertEqual((len(self.deliveries(510)), len(self.popups(510))), (1, 2))
        self.assertEqual(self.state(510)["notified"], {"aaaaaaa1": True})

    def test_a_long_run_of_misses_stays_at_the_cap(self):
        self.subscribe(512, 1)
        self.live(512, 1, live=False)
        self.observe(512)
        self.due_now(512, 1, n=2000)
        self.observe(512, "c2")
        got = self.backoff(512, 1)
        self.assertEqual(got["n"], 2001)
        self.assertAlmostEqual(got["until"] - time.time(), 3600, delta=15)

    def test_a_failover_reaches_an_unread_target_still_backed_off(self):
        self.subscribe(513, 1, 2)
        s = self.observe(513)
        self.put(513, lambda st: st.update(backoff={"key": s["wake_key"], "to": {conv(513, 2): {"n": 3, "until": 2e9}}}))
        self.call(513, "session", {"conv": conv(513, 1), "live": False})
        self.assertEqual([r["request"]["conv"] for r in self.deliveries(513)], [conv(513, 1), conv(513, 2)])
        self.assertEqual(self.state(513)["owner"], conv(513, 2))

    def test_the_backoff_resets_on_an_ack(self):
        self.subscribe(506, 1)
        s = self.observe(506)
        self.put(506, lambda st: st.update(backoff={"key": s["wake_key"], "to": {conv(506, 1): {"n": 3, "until": 0}}}))
        self.assertTrue(self.ack(506, 1)["acked"])
        self.assertNotIn("backoff", self.state(506))


@unittest.skipIf(durable_harness.skip_reason(), durable_harness.skip_reason())
class BackoffFailoverTests(Wakes, unittest.TestCase):
    ACK_S, POLL_S = "1", "3600"

    def test_a_backed_off_target_still_gets_the_failover_and_the_human_the_pop_up_at_the_ack_timeout(self):
        self.subscribe(511, 1, 2)
        self.live(511, 1, live=False)
        s = self.observe(511)
        self.assertEqual([(r["request"]["conv"], r["reply"]["result"]) for r in self.deliveries(511)],
                         [(conv(511, 1), "failed"), (conv(511, 2), "delivered")])
        self.assertEqual(self.backoff(511, 1)["n"], 1)
        self.settled(511, 1)
        wait_until(lambda: "missed" in self.state(511))
        self.assertEqual([r["request"]["conv"] for r in self.deliveries(511)], [conv(511, 1), conv(511, 2)])
        self.assertEqual(self.statuses(511), [("1", "offline", "deliver failed"), ("2", "offline", "no ack")])
        self.assertEqual((self.state(511)["missed"]["key"], len(self.popups(511))), (s["wake_key"], 1))

    backoff = BackoffTests.backoff


@unittest.skipIf(durable_harness.skip_reason(), durable_harness.skip_reason())
class AckTests(Wakes, unittest.TestCase):
    ACK_S = "1"

    def test_an_unacked_wake_fails_over_after_the_timeout(self):
        self.subscribe(105, 1, 2)
        s = self.observe(105)
        wait_until(lambda: len(self.sends(105)) == 2)
        got = self.sends(105)
        self.assertEqual([e.split()[1] for e in got], ["a105/s1", "a105/s2"])
        self.assertIn("Next if you don't answer: none.", got[1])
        self.settled(105, 1)
        st = self.state(105)
        self.assertEqual(self.statuses(105), [("1", "offline", "no ack"), ("2", "active", None)])
        self.assertEqual((st["owner"], st["pending"]["to"], st["pending"]["key"], st["delivered"][s["wake_key"]]),
                         (conv(105, 2), conv(105, 2), s["wake_key"], conv(105, 2)))
        self.observe(105, "c2")
        self.assertEqual(len(self.sends(105)), 2)

    def test_a_who_failure_during_failover_retries_instead_of_losing_the_wake(self):
        self.subscribe(122, 1, 2)
        self.observe(122)
        self.flag("who-down")
        self.settled(122, 1)
        st = self.state(122)
        self.assertEqual((len(self.sends(122)), st["pending"]["to"], st["pending"]["phase"]), (1, conv(122, 2), "retry"))
        self.assertEqual(self.statuses(122), [("1", "offline", "no ack"), ("2", "active", None)])
        self.flag("who-down", False)
        wait_until(lambda: self.state(122).get("owner") == conv(122, 2))
        self.assertEqual(len(self.sends(122)), 2)

    def test_the_owner_pushing_acks_and_another_subscriber_does_not(self):
        self.subscribe(108, 1, 2)
        self.observe(108)
        self.call(108, "subscribe", {"sub": sub(108, 2, push={"sha": "c1", "at": 5})})
        self.assertIn("pending", self.state(108))
        self.call(108, "subscribe", {"sub": sub(108, 1, push={"sha": "c2", "at": 6})})
        self.assertNotIn("pending", self.state(108))
        self.settled(108, 1)
        self.assertEqual(len(self.sends(108)), 1)
        self.assertEqual(self.statuses(108), [("1", "active", None), ("2", "active", None)])

    def test_a_declined_owner_stays_declined_when_its_timeout_fires(self):
        self.subscribe(120, 1, 2)
        self.observe(120)
        self.h.wait_completed(self.h.send("PR", URL.format(120), "decline", {"conv": conv(120, 1)}))
        self.wait_undelayed(120)
        self.settled(120, 1)
        wait_until(lambda: self.state(120).get("owner") == conv(120, 2))
        self.assertEqual(len(self.sends(120)), 2)
        self.assertEqual(self.statuses(120), [("1", "declined", None), ("2", "active", None)])

    def test_nobody_left_sets_missed_and_pops_up_once_per_head(self):
        self.subscribe(109, 1, push={"sha": "aaaaaaa1", "at": 5})
        s = self.observe(109)
        self.settled(109, 1)
        wait_until(lambda: "missed" in self.state(109))
        st = self.state(109)
        self.assertEqual(self.statuses(109), [("1", "offline", "no ack")])
        self.assertEqual((st["missed"]["key"], st["notified"], "owner" in st, "pending" in st),
                         (s["wake_key"], {"aaaaaaa1": True}, False, False))
        self.assertTrue(st["missed"]["packet"].startswith("WAKE ci-failed"))
        self.assertNotIn("You own this wake", st["missed"]["packet"])
        pops = [e for e in self.sends(109) if e.startswith("send --notify me ")]
        self.assertEqual(len(pops), 1)
        self.assertIn("cd /w/109/1 && claude --resume c109-1", pops[0])
        self.observe(109, "c2", sha="aaaaaaa1", flags=("ci-failed", "conflict"))
        self.settled(109, 2)
        wait_until(lambda: self.state(109).get("missed", {}).get("key", s["wake_key"]) != s["wake_key"])
        self.assertEqual(len([e for e in self.sends(109) if e.startswith("send --notify")]), 1)
        self.assertEqual(len([e for e in self.sends(109) if e.startswith("send a109")]), 2, "a new key reaches it")
        self.observe(109, "c3", sha="ccccccc3")
        self.settled(109, 3)
        wait_until(lambda: len([e for e in self.sends(109) if e.startswith("send --notify")]) == 2)
        self.assertEqual(set(self.state(109)["notified"]), {"aaaaaaa1", "ccccccc3"})

    def test_a_pr_that_turns_healthy_before_the_timeout_does_not_fail_over(self):
        self.subscribe(125, 1, 2)
        self.observe(125)
        self.observe(125, "c2", flags=())
        self.assertNotIn("pending", self.state(125))
        self.settled(125, 1)
        self.assertEqual(len(self.sends(125)), 1)
        self.assertEqual(self.statuses(125), [("1", "active", None), ("2", "active", None)])

    def test_a_wake_left_unanswered_goes_no_ack_and_pops_up_and_an_acked_one_keeps_its_session_the_owner(self):
        why = "the bot's review found nothing to fix"
        for n, acked in ((140, False), (141, True)):
            with self.subTest(acked=acked):
                self.subscribe(n, 1)
                s = self.observe(n)
                if acked:
                    self.assertEqual(self.ack(n, 1, why), {"acked": True, "key": s["wake_key"], "popped": None})
                    st = self.state(n)
                    self.assertNotIn("pending", st)
                    [row] = st["acks"]
                    self.assertRegex(row.pop("at"), r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
                    self.assertEqual(row, {"key": s["wake_key"], "conv": conv(n, 1), "reason": why, "ask": False,
                                           "popped": None})
                self.settled(n, 1)
                st = self.state(n)
                if acked:
                    self.assertEqual((self.statuses(n), st["owner"], self.popups(n)),
                                     ([("1", "active", None)], conv(n, 1), []))
                    self.assertEqual(st["delivered"], {s["wake_key"]: conv(n, 1)})
                else:
                    self.assertEqual((self.statuses(n), "owner" in st), ([("1", "offline", "no ack")], False))
                    [pop] = self.popups(n)
                    self.assertIn("no subscriber can take it", pop)
        self.observe(141, "c2")
        self.assertEqual(len(self.sends(141)), 1, "the acked state does not wake it again")
        self.observe(141, "c3", sha="bbbbbbb2")
        self.assertEqual([e.split()[1] for e in self.sends(141)], ["a141/s1", "a141/s1"], "a new state does")

    def missed(self, n, *ks):
        self.subscribe(n, *ks)
        s = self.observe(n)
        self.settled(n, len(ks))
        wait_until(lambda: "missed" in self.state(n))
        return s

    def woken(self, n):
        return [e for e in self.sends(n) if e.startswith(f"send a{n}/")]

    def test_a_late_ack_after_no_ack_counts_and_the_next_wake_reaches_its_session(self):
        why = "it took a while, but nothing to push"
        s = self.missed(170, 1)
        self.assertEqual(self.statuses(170), [("1", "offline", "no ack")])
        [pop] = self.popups(170)
        self.assertIn("no subscriber can take it", pop)
        self.assertEqual(self.ack(170, 1, why), {"acked": True, "key": s["wake_key"], "popped": None})
        st = self.state(170)
        self.assertEqual((self.statuses(170), st.get("owner"), "missed" in st, "pending" in st),
                         ([("1", "active", None)], conv(170, 1), False, False))
        [row] = st["acks"]
        row.pop("at")
        self.assertEqual(row, {"key": s["wake_key"], "conv": conv(170, 1), "reason": why, "ask": False, "popped": None,
                               "late": True})
        self.observe(170, "c2")
        self.assertEqual((len(self.woken(170)), len(self.popups(170))), (1, 1), "the late ack re-offers nothing")
        new = self.observe(170, "c3", sha="bbbbbbb2")
        wait_until(lambda: len(self.woken(170)) == 2)
        self.assertEqual(self.state(170)["delivered"].get(new["wake_key"]), conv(170, 1))

    def test_a_no_ack_subscriber_is_offered_the_next_wake_key(self):
        self.missed(175, 1)
        self.assertEqual(self.statuses(175), [("1", "offline", "no ack")])
        self.observe(175, "c2")
        self.assertEqual(len(self.woken(175)), 1, "the wake it did not ack is not offered again")
        new = self.observe(175, "c3", sha="bbbbbbb2")
        wait_until(lambda: len(self.woken(175)) == 2)
        self.assertTrue(self.woken(175)[1].startswith("send a175/s1 WAKE ci-failed · PR #175 @ bbbbbbb"))
        self.assertEqual(self.state(175)["delivered"].get(new["wake_key"]), conv(175, 1))

    def push(self, n, k, sha, branch=True):
        """k pushes sha now: the subscribe Branch.subscribe forwards (branch), else the one Branch.promote sends."""
        self.live(n, k)
        self.call(n, "subscribe", {"sub": sub(n, k, push={"sha": sha, "at": int(time.time())}), "take": False,
                                   **({"branch": True} if branch else {})})

    def test_a_push_of_another_head_by_the_session_the_missed_wake_went_to_answers_it(self):
        s = self.missed(176, 1)
        self.push(176, 1, "bbbbbbb2")
        st = self.state(176)
        self.assertEqual((len(self.woken(176)), "missed" in st, "owner" in st, self.statuses(176)),
                         (1, False, False, [("1", "active", None)]),
                         "the missed wake is not offered again, and the push takes no ownership")
        self.assertEqual(st["delivered"], {s["wake_key"]: conv(176, 1)})
        new = self.observe(176, "c2", sha="bbbbbbb2")
        wait_until(lambda: len(self.woken(176)) == 2)
        self.assertTrue(self.woken(176)[1].startswith("send a176/s1 WAKE ci-failed · PR #176 @ bbbbbbb"))
        self.assertEqual(self.state(176)["delivered"].get(new["wake_key"]), conv(176, 1))

    def test_a_push_answers_the_missed_wake_while_another_keys_offer_waits_on_its_report(self):
        self.missed(177, 1)
        self.flag("slow-a177_s1")
        url, threaded = URL.format(177), pr_facts(177, flags=("ci-failed", "review-threads"), threads=[THREAD])
        self.h.wait_completed(self.h.send("PR", url, "observe", {"facts": threaded, "cycle": "c2"}, f"observe:{url}:c2"))
        wait_until(lambda: len(self.woken(177)) == 2)
        owner = self.state(177).get("owner")
        self.h.call("PR", url, "subscribe", {"sub": sub(177, 1, push={"sha": "bbbbbbb2", "at": int(time.time())}),
                                             "take": False, "branch": True})
        st = self.state(177)
        self.assertEqual((st["pending"]["phase"], "missed" in st, st.get("owner")), ("offered", False, owner))
        self.wait_undelayed(177)
        self.assertEqual([e.split(" · ")[0] for e in self.woken(177)],
                         ["send a177/s1 WAKE ci-failed", "send a177/s1 WAKE ci-failed+review-threads"])

    def test_a_push_from_a_session_the_missed_wake_never_went_to_or_of_its_own_head_gets_the_missed_packet(self):
        for n, k, sha in ((178, 2, "bbbbbbb2"), (179, 1, "aaaaaaa1")):
            with self.subTest(k=k, sha=sha):
                self.missed(n, 1)
                self.push(n, k, sha)
                wait_until(lambda: len(self.woken(n)) >= 2)
                self.assertEqual([e.split(" · ")[0] for e in self.woken(n)[:2]],
                                 [f"send a{n}/s1 WAKE ci-failed", f"send a{n}/s{k} WAKE ci-failed"])

    def test_a_push_branch_promote_carries_leaves_the_missed_wake_to_its_session(self):
        # Branch.promote forwards each push its branch kept, which may predate the wake.
        self.missed(182, 1)
        self.push(182, 1, "bbbbbbb2", branch=False)
        wait_until(lambda: len(self.woken(182)) >= 2)
        self.assertEqual([e.split(" · ")[0] for e in self.woken(182)], ["send a182/s1 WAKE ci-failed"] * 2)

    def test_a_push_that_answers_the_missed_wake_retires_its_offer_to_another_subscriber(self):
        url = URL.format(183)
        self.missed(183, 1)
        self.flag("slow-a183_s2")
        self.flag("fail-a183_s2")
        self.live(183, 2)
        self.h.call("PR", url, "subscribe", {"sub": sub(183, 2)})
        wait_until(lambda: len(self.woken(183)) == 2)
        self.h.call("PR", url, "subscribe", {"sub": sub(183, 1, push={"sha": "bbbbbbb2", "at": int(time.time())}),
                                             "take": False, "branch": True})
        self.wait_undelayed(183)
        st = self.state(183)
        self.assertEqual(([e.split(" · ")[0] for e in self.woken(183)], "pending" in st, "missed" in st, "owner" in st),
                         (["send a183/s1 WAKE ci-failed", "send a183/s2 WAKE ci-failed"], False, False, False),
                         "the failed offer's report hands the answered wake to nobody")

    def test_a_late_ack_with_ask_pops_the_human_up(self):
        s = self.missed(171, 1)
        self.assertEqual(self.ack(171, 1, "merge now?", ask=True), {"acked": True, "key": s["wake_key"], "popped": True})
        pops = self.popups(171)
        self.assertEqual(len(pops), 2)
        self.assertIn("asks you: merge now?", pops[1])
        self.assertEqual({k: self.state(171)["acks"][0][k] for k in ("ask", "popped", "late")},
                         {"ask": True, "popped": True, "late": True})

    def test_a_late_ack_from_one_that_never_held_the_key_a_declined_one_or_with_nothing_missed_acks_nothing(self):
        self.missed(172, 1)
        self.put(172, lambda st: st["subscribers"].append(dict(st["subscribers"][0], owner=conv(172, 2),
                                                               conv=conv(172, 2), status="active", offline=None)))
        self.missed(173, 1)
        self.call(173, "decline", {"conv": conv(173, 1)})
        self.missed(174, 1)
        self.observe(174, "c2", flags=())
        self.assertNotIn("missed", self.state(174))
        for n, k in ((172, 2), (172, 9), (173, 1), (174, 1)):
            with self.subTest(n=n, k=k):
                before = self.state(n)
                self.assertEqual(self.ack(n, k), {"acked": False})
                self.assertEqual(self.state(n), before)


@unittest.skipIf(durable_harness.skip_reason(), durable_harness.skip_reason())
class PRAckTests(Wakes, unittest.TestCase):
    """PR.ack, cos ack's handler: a session answers the wake it holds with no push."""

    def test_only_the_session_that_holds_the_delivered_wake_acks_it(self):
        self.subscribe(150, 1, 2)
        self.observe(150)
        before = self.state(150)
        for k in (2, 9):
            self.assertEqual(self.ack(150, k), {"acked": False}, "another subscriber, a stranger")
        self.assertEqual(self.state(150), before)
        self.subscribe(151, 1)
        self.observe(151)
        self.call(151, "decline", {"conv": conv(151, 1)})
        before = self.state(151)
        self.assertEqual(before["pending"]["to"], conv(151, 1), "decline leaves the pending wake")
        self.assertEqual(self.ack(151, 1), {"acked": False})
        self.assertEqual(self.state(151), before)

    def test_a_wake_still_offered_is_not_acked_and_one_with_no_phase_is(self):
        self.subscribe(152, 1)
        s = self.observe(152)
        self.put(152, lambda st: st["pending"].update(phase="offered"))
        before = self.state(152)
        self.assertEqual(self.ack(152, 1), {"acked": False})
        self.assertEqual(self.state(152), before)
        self.put(152, lambda st: st["pending"].pop("phase"))
        self.assertEqual(self.ack(152, 1), {"acked": True, "key": s["wake_key"], "popped": None},
                         "an earlier build's pending was delivered")

    def test_a_repeated_ack_with_one_idempotency_key_is_one_row(self):
        self.subscribe(153, 1)
        s = self.observe(153)
        first = self.ack(153, 1, idem="ack:153:once")
        self.assertEqual((first, self.ack(153, 1, idem="ack:153:once")),
                         ({"acked": True, "key": s["wake_key"], "popped": None},) * 2)
        self.assertEqual(self.ack(153, 1), {"acked": False}, "a new key finds the wake answered")
        st = self.state(153)
        self.assertEqual((len(st["acks"]), st["owner"]), (1, conv(153, 1)))

    def test_an_ack_that_asks_pops_the_human_up_once_and_records_whether_it_went_out(self):
        question = "merge now, or wait for alice's review?"
        self.subscribe(154, 1)
        s = self.observe(154)
        self.assertEqual(self.ack(154, 1, question, ask=True), {"acked": True, "key": s["wake_key"], "popped": True})
        [pop] = self.popups(154)
        for part in (question, "a154/s1", "cd /w/154/1 && claude --resume c154-1"):
            self.assertIn(part, pop)
        self.assertEqual({k: self.state(154)["acks"][0][k] for k in ("ask", "popped")}, {"ask": True, "popped": True})
        self.subscribe(155, 1)
        s = self.observe(155)
        self.flag("fail---notify")
        self.assertEqual(self.ack(155, 1, question, ask=True), {"acked": True, "key": s["wake_key"], "popped": False})
        st = self.state(155)
        self.assertEqual(("pending" in st, st["acks"][0]["popped"]), (False, False), "the ack holds without its pop-up")
        self.assertEqual(len(self.popups(155)), 1)

    def test_a_bad_ack_fails_terminally_and_writes_nothing(self):
        self.subscribe(156, 1)
        self.observe(156)
        before = self.state(156)
        good = {"conv": conv(156, 1), "reason": "nothing to push", "ask": False}
        for bad in ([], {}, dict(good, conv="nope"), dict(good, reason=""), dict(good, reason=" \n"),
                    dict(good, reason=7), dict(good, ask="yes"), {k: v for k, v in good.items() if k != "ask"},
                    dict(good, more=1)):
            with self.subTest(arg=bad), self.assertRaises(ingress.Error):
                self.h.call("PR", URL.format(156), "ack", bad)
        self.assertEqual(self.state(156), before)


@unittest.skipIf(durable_harness.skip_reason(), durable_harness.skip_reason())
class SessionTests(Wakes, unittest.TestCase):
    ACK_S = "60"

    def session(self, n, k, live):
        return self.call(n, "session", {"conv": conv(n, k), "live": live})

    def test_an_ending_owner_hands_its_pending_wake_to_the_next_subscriber_at_once(self):
        self.subscribe(201, 1, 2)
        s = self.observe(201)
        armed = self.state(201)["pending"]
        self.assertEqual(self.session(201, 1, False), {"changed": True, "packet": None})
        self.assertEqual([e.split()[1] for e in self.sends(201)], ["a201/s1", "a201/s2"])
        self.assertEqual(self.statuses(201), [("1", "offline", "session ended"), ("2", "active", None)])
        st = self.state(201)
        self.assertEqual((st["owner"], st["pending"]["to"], st["delivered"][s["wake_key"]]),
                         (conv(201, 2), conv(201, 2), conv(201, 2)))
        self.h.wait_completed(self.h.send("PR", URL.format(201), "timeout", armed))
        self.wait_undelayed(201)
        self.assertEqual(self.state(201), st)
        self.assertEqual(self.session(201, 1, False), {"changed": False, "packet": None})
        self.assertEqual((self.state(201), len(self.sends(201))), (st, 2))

    def test_an_ending_subscriber_that_is_not_the_owner_leaves_the_owner_its_wake(self):
        self.subscribe(202, 1, 2)
        self.observe(202)
        before = self.state(202)
        self.assertEqual(self.session(202, 2, False), {"changed": True, "packet": None})
        self.assertEqual(self.statuses(202), [("1", "active", None), ("2", "offline", "session ended")])
        st = self.state(202)
        self.assertEqual((st["owner"], st["pending"], len(self.sends(202))), (conv(202, 1), before["pending"], 1))

    def test_an_ending_owner_with_no_wake_pending_gives_up_the_pr(self):
        self.subscribe(208, 1, 2)
        self.observe(208)
        self.call(208, "subscribe", {"sub": sub(208, 1, push={"sha": "c1", "at": 5})})
        self.assertEqual(self.session(208, 1, False), {"changed": True, "packet": None})
        st = self.state(208)
        self.assertEqual(("owner" in st, "pending" in st, len(self.sends(208))), (False, False, 1))

    def test_an_ended_session_seen_live_at_the_next_wake_is_revived(self):
        self.subscribe(209, 1)
        self.session(209, 1, False)
        self.observe(209)
        self.assertEqual(self.statuses(209), [("1", "active", None)])
        self.assertEqual([e.split()[1] for e in self.sends(209)], ["a209/s1"])

    def test_a_resume_hook_run_twice_at_once_prints_the_missed_wake_once(self):
        self.subscribe(230, 1)
        s = self.observe(230)
        self.session(230, 1, False)
        self.assertEqual(self.state(230)["missed"]["key"], s["wake_key"])
        first, second = hook_twice(self.h, "SessionStart", 230, 1, source="resume", cwd="/w/230/1")
        self.assertEqual(first, "")
        self.assertTrue(second.startswith(f"cos: a WAKE for {URL.format(230)} came while this session was closed:\nWAKE"),
                        second)

    def test_a_resumed_session_takes_the_wake_it_missed_without_a_reason_send(self):
        self.subscribe(203, 1)
        s = self.observe(203)
        armed = self.state(203)["pending"]
        self.session(203, 1, False)
        self.assertEqual(self.state(203)["missed"]["key"], s["wake_key"])
        sent = self.sends(203)
        got = self.session(203, 1, True)
        self.assertEqual(self.sends(203), sent)
        self.assertTrue(got["changed"])
        lines = got["packet"].split("\n")
        self.assertTrue(lines[0].startswith("WAKE ci-failed · PR #203 @ aaaaaaa"), lines[0])
        self.assertEqual(lines[-3:], footer(203, "none"))
        st = self.state(203)
        self.assertEqual(self.statuses(203), [("1", "active", None)])
        self.assertEqual((st["owner"], st["delivered"][s["wake_key"]], st["pending"]["to"], "missed" in st),
                         (conv(203, 1), conv(203, 1), conv(203, 1), False))
        self.assertEqual(self.owner(203, 1)["wake"]["key"], s["wake_key"], "its Owner records the printed wake")
        # the delayed send reaches sys_invocation a few ms after PR.session returns
        wait_until(lambda: len(self.timeouts(203)) >= 2)
        self.assertEqual(len(self.timeouts(203)), 2, "the resumed assignment arms its own timer")
        self.assertEqual(self.session(203, 1, True), {"changed": False, "packet": None})
        self.h.wait_completed(self.h.send("PR", URL.format(203), "timeout", armed))
        self.wait_undelayed(203)
        self.assertEqual(self.state(203), st)
        self.h.wait_completed(self.h.send("PR", URL.format(203), "timeout", st["pending"]))
        self.wait_undelayed(203)
        self.assertEqual(self.statuses(203), [("1", "offline", "no ack")])
        self.assertEqual(self.state(203)["missed"]["key"], s["wake_key"])

    def test_a_session_that_died_holding_a_wake_unacked_gets_it_again_when_resumed(self):
        self.subscribe(231, 1)
        s = self.observe(231)
        armed = self.state(231)["pending"]
        self.assertEqual((armed["to"], armed["phase"]), (conv(231, 1), "delivered"))
        # Killed before it acked (a reboot sends no SessionEnd that lands): the PR still sees it holding the wake.
        resume = {"conv": conv(231, 1), "live": True, "person": "me", "pane": "block:new", "cwd": "/w/231/1"}
        got = self.call(231, "session", resume)
        lines = got["packet"].split("\n")
        self.assertTrue(lines[0].startswith("WAKE ci-failed · PR #231 @ aaaaaaa"), lines[0])
        self.assertEqual(lines[-3:], footer(231, "none"))
        self.assertEqual(len(self.sends(231)), 1, "the hook prints it: no Reason send")
        st = self.state(231)
        self.assertEqual((st["owner"], st["pending"]["to"], st["pending"]["phase"], st["delivered"][s["wake_key"]]),
                         (conv(231, 1), conv(231, 1), "delivered", conv(231, 1)))
        self.assertNotEqual(st["pending"]["gen"], armed["gen"])
        wait_until(lambda: len(self.timeouts(231)) >= 2)
        self.assertEqual(len(self.timeouts(231)), 2, "the new delivery arms its own timer")
        # The same start's second hook (a chief's own settings carry it beside its --settings) prints nothing more.
        self.assertEqual(self.call(231, "session", resume), {"changed": False, "packet": None})
        self.h.wait_completed(self.h.send("PR", URL.format(231), "timeout", armed))
        self.wait_undelayed(231)
        self.assertEqual(self.state(231), st, "the first delivery's timer does nothing")
        self.assertEqual(self.call(231, "ack", {"conv": conv(231, 1), "reason": "nothing to push", "ask": False}),
                         {"acked": True, "key": s["wake_key"], "popped": None})
        self.h.wait_completed(self.h.send("PR", URL.format(231), "timeout", st["pending"]))
        self.wait_undelayed(231)
        st = self.state(231)
        self.assertEqual((st["owner"], "pending" in st, "missed" in st, self.statuses(231)),
                         (conv(231, 1), False, False, [("1", "active", None)]), "acked: its timer does nothing")

    def test_a_session_ended_uncleanly_keeps_its_wake_and_one_that_exited_hands_it_on(self):
        # A SIGTERM (a restart, pkill) or a closed pane ends a Claude Code session with reason other, and cos revive
        # --auto resumes it: its hook hands nothing on, so nobody is popped up, and its resume prints the wake again.
        self.subscribe(232, 1)
        self.observe(232)
        before = self.state(232)
        self.assertEqual(hook_twice(self.h, "SessionEnd", 232, 1, reason="other"), ["", ""])
        self.wait_undelayed(232)
        self.assertEqual((self.state(232), self.popups(232)), (before, []))
        first, second = hook_twice(self.h, "SessionStart", 232, 1, source="resume", cwd="/w/232/1")
        self.assertEqual(first, "")
        self.assertTrue(second.startswith(f"cos: a WAKE for {URL.format(232)} came while this session was closed:\nWAKE"),
                        second)
        self.assertEqual((self.state(232)["pending"]["to"], self.popups(232)), (conv(232, 1), []))
        # /exit is a clean exit: the wake goes on at once, here to nobody, so the human is popped up.
        self.subscribe(233, 1)
        s = self.observe(233)
        self.assertEqual(hook_twice(self.h, "SessionEnd", 233, 1, reason="prompt_input_exit"), ["", ""])
        wait_until(lambda: "missed" in self.state(233))
        self.wait_undelayed(233)
        self.assertEqual((self.statuses(233), self.state(233)["missed"]["key"], len(self.popups(233))),
                         ([("1", "offline", "session ended")], s["wake_key"], 1))

    def test_a_resumed_session_records_its_new_pane_and_its_next_wake_goes_there(self):
        self.subscribe(216, 1)
        self.assertEqual(self.call(216, "session", {"conv": conv(216, 1), "live": True, "person": "me",
                                                    "pane": "block:new", "cwd": "/w/216/new"}),
                         {"changed": True, "packet": None})
        entry = self.state(216)["subscribers"][0]
        self.assertEqual((entry["person"], entry["pane"], entry["cwd"]), ("me", "block:new", "/w/216/new"))
        self.observe(216)
        [got] = self.deliveries(216)
        self.assertEqual((got["request"]["pane"], got["request"]["cwd"]), ("block:new", "/w/216/new"))

    def test_a_resume_leaves_a_live_owner_its_pr(self):
        self.subscribe(204, 1, 2)
        self.observe(204)
        self.session(204, 2, False)
        self.assertEqual(self.session(204, 2, True), {"changed": True, "packet": None})
        self.assertEqual(self.statuses(204), [("1", "active", None), ("2", "active", None)])
        self.assertEqual((self.state(204)["owner"], len(self.sends(204))), (conv(204, 1), 1))

    def test_a_resume_leaves_a_missed_wake_to_the_session_that_took_the_pr(self):
        self.subscribe(205, 1)
        self.live(205, 1, live=False)
        self.observe(205)
        self.flag("who-down")
        self.live(205, 2)
        self.call(205, "subscribe", {"sub": sub(205, 2), "take": True})
        self.flag("who-down", False)
        self.assertEqual(self.session(205, 1, True), {"changed": True, "packet": None})
        st = self.state(205)
        self.assertEqual((st["owner"], "missed" in st), (conv(205, 2), True))

    def test_a_declined_subscriber_ending_or_resuming_changes_nothing(self):
        self.subscribe(206, 1, 2)
        self.h.wait_completed(self.h.send("PR", URL.format(206), "decline", {"conv": conv(206, 2)}))
        self.wait_undelayed(206)
        self.live(206, 1, live=False)
        self.observe(206)
        before = self.state(206)
        self.assertIn("missed", before)
        for live in (False, True):
            self.assertEqual(self.session(206, 2, live), {"changed": False, "packet": None})
        self.assertEqual(self.session(206, 9, True), {"changed": False, "packet": None})
        self.assertEqual(self.state(206), before)

    def test_a_malformed_session_call_fails_terminally(self):
        for arg in ({"conv": "nope", "live": True}, {"owner": "claude-code:x", "live": True},
                    {"owner": "cos-x/t", "live": False}, {"owner": "cos-x/t", "live": True, "delivered": True},
                    {"owner": "cos-x/t", "live": True, "key": "a/b/c"},
                    {"owner": "cos-x/t", "conv": conv(207, 1), "live": True},
                    {"conv": conv(207, 1), "live": True, "delivered": True, "key": "a/b/c"},
                    {"conv": conv(207, 1), "live": False, "pane": "block:x"},
                    {"conv": conv(207, 1), "live": True, "person": 7}):
            with self.subTest(arg=arg), self.assertRaises(durable_harness.ingress.Error):
                self.call(207, "session", arg)
        self.assertEqual(self.state(207), {})

    def test_a_take_supersedes_an_offer_still_waiting_on_its_report(self):
        self.subscribe(292, 1, 2)
        self.flag("slow-a292_s1")
        url, s = URL.format(292), pr_state(292)
        self.h.send("PR", url, "observe", {"facts": pr_facts(292), "cycle": "c1"}, f"observe:{url}:c1")
        wait_until(lambda: self.sends(292))
        self.assertEqual(self.state(292)["pending"]["phase"], "offered")
        self.call(292, "subscribe", {"sub": sub(292, 2), "take": True})
        st = self.state(292)
        self.assertEqual((st["owner"], st["delivered"][s["wake_key"]], st["pending"]["to"]), (conv(292, 2),) * 3,
                         "the first offer's late delivered report changes nothing")
        self.assertEqual([e.split()[1] for e in self.sends(292)], ["a292/s1", "a292/s2"])

    def test_a_late_report_for_an_older_offer_changes_nothing(self):
        self.subscribe(210, 1, 2)
        s = self.observe(210)
        st = self.state(210)
        self.assertEqual((st["owner"], st["pending"]["phase"]), (conv(210, 1), "delivered"))
        base = {"owner": conv(210, 1), "key": s["wake_key"], "gen": st["pending"]["gen"], "why": "", "address": "x"}
        for late in ({"gen": "inv_an_older_offer", "result": "failed", "why": "send failed"},
                     {"result": "failed", "why": "send failed"}, {"owner": conv(210, 2), "result": "delivered"},
                     {"key": "bbbbbbb2/ci-failed/", "result": "delivered"}):
            self.call(210, "report", dict(base, **late))
        self.assertEqual((self.state(210), len(self.sends(210))), (st, 1))
        with self.assertRaises(durable_harness.ingress.Error):
            self.call(210, "report", dict(base, result="failed"))

    def test_a_session_owner_holding_two_prs_keeps_each_prs_wake_and_marks_apart(self):
        chief = {"conv": "claude-code:chief", "address": "a/chief", "worktree": "/w/chief", "via": "push", "person": "me"}
        (self.h.stubs / "who-chief.json").write_text(json.dumps({"person": "me", "sessions": [
            {"is_me": True, "status": "online", "address": "a/chief", "since": 1}]}))
        for n in (211, 212):
            self.call(n, "subscribe", {"sub": chief})
        a = self.observe(211)
        b = self.observe(212, flags=("review-threads",), threads=[THREAD], rerequest=["alice"])
        prs = self.h.state("Owner", "claude-code:chief")["prs"]
        self.assertEqual({u: e["wake"]["key"] for u, e in prs.items()},
                         {URL.format(211): a["wake_key"], URL.format(212): b["wake_key"]})
        self.assertEqual([(e.get("rerequested"), "ci" in e) for e in (prs[URL.format(211)], prs[URL.format(212)])],
                         [(None, True), ({"alice": b["sha"]}, False)])
        self.assertEqual([e.split()[1] for e in self.sends(211) + self.sends(212)], ["a/chief", "a/chief"])
        for n, left in ((211, {URL.format(212)}), (212, None)):
            self.observe(n, "c2", state="MERGED", flags=())
            self.call(n, "prune", {"at": self.state(n)["ended"]["at"]})
            self.assertEqual(self.state(n), {})
            got = self.h.state("Owner", "claude-code:chief")
            self.assertEqual(set(got["prs"]) if left else got, left or {})

    def test_a_session_packet_carries_its_ci_round_from_2(self):
        self.subscribe(213, 1)
        for n in (1, 2, 3):
            self.observe(213, f"c{n}", sha=f"aaaaaaa{n}")
        self.observe(213, "c4", sha="aaaaaaa4", flags=(), checks={"rollup": "SUCCESS", "failed": []})
        self.observe(213, "c5", sha="aaaaaaa5")
        got = [e for e in self.sends(213) if not e.startswith("send --notify")]
        self.assertEqual([e.split("\n")[1].split(":")[0] for e in got], ["failed", "round 2", "round 3", "failed"])
        self.assertTrue(got[1].startswith("send a213/s1 WAKE ci-failed · PR #213 @ aaaaaaa"), got[1])
        self.assertNotIn("chief", got[2], "a session has no chief to tell")
        self.assertEqual(self.owner(213, 1)["ci"]["round"], 1, "a green read started the rounds over")

    def test_legacy_entries_pending_and_marks_read_as_before_and_are_rewritten(self):
        url, s = URL.format(214), pr_state(214, rerequest=["alice"])
        old = [{"conv": conv(214, k), "address": f"me/s214-{k}", "worktree": f"/w/214/{k}", "via": "watch",
                "status": "active", "since": "2026-11-01T00:00:00Z", "push": None, "offline": None} for k in (1, 2)]
        pending = {"key": s["wake_key"], "to": conv(214, 1), "at": "2026-11-01T00:00:00Z", "gen": "inv_old"}
        state = {"subscribers": old, "owner": conv(214, 1), "pending": pending, "delivered": {s["wake_key"]: conv(214, 1)},
                 "wake": {"key": s["wake_key"], "packet": "WAKE ci-failed · PR #214"},
                 "popped": {"aaaaaaa1": "2026-11-01T00:00:00Z"}, "rerequested": {"alice": "aaaaaaa1"}}
        ingress.request(ingress.admin_url() + "/services/PR/state", {"object_key": url, "new_state": {
            k: list(json.dumps(v).encode()) for k, v in state.items()}}, method="POST", timeout=10)
        for k in (1, 2):
            self.live(214, k)
        self.observe(214, rerequest=["alice"])
        self.assertEqual((self.sends(214), self.gh_posts(214)), ([], []), "the old marks hold at this head")
        self.assertEqual({k: self.owner(214, 1)[k] for k in ("ready", "rerequested")},
                         {"ready": state["popped"], "rerequested": state["rerequested"]})
        self.assertEqual([k for k in ("popped", "rerequested") if k in self.state(214)], [])
        self.assertNotIn("owner", self.state(214)["subscribers"][0], "a handler that writes no entry leaves them")
        self.h.wait_completed(self.h.send("PR", url, "timeout", pending))
        self.wait_undelayed(214)
        st = self.state(214)
        self.assertEqual([(x["owner"], x["status"], (x["offline"] or {}).get("why")) for x in st["subscribers"]],
                         [(conv(214, 1), "offline", "no ack"), (conv(214, 2), "active", None)])
        self.assertEqual((st["owner"], st["pending"]["phase"], [e.split()[1] for e in self.sends(214)]),
                         (conv(214, 2), "delivered", ["a214/s2"]))

    def test_an_old_lead_entry_keeps_delivering_to_its_conversation(self):
        url, s = URL.format(215), pr_state(215)
        # An earlier build's state: the lead's push-made entry, its ledger's binding with no conversation, and an
        # offer its lead Owner held and never answered.
        pushed = {"owner": "cos-x/t", "conv": conv(215, 1), "address": "me/s215-1", "worktree": "/w/215/1", "via": "push",
                  "status": "active", "since": "2026-11-01T00:00:00Z", "push": {"sha": "s0", "at": 5}, "offline": None}
        bound = dict(pushed, owner="cos-x/u", conv=None, address="", worktree="", via="ledger", push=None)
        state = {"subscribers": [pushed, bound], "owner": "cos-x/t", "wake": {"key": s["wake_key"], "packet": "WAKE old"},
                 "pending": {"key": s["wake_key"], "to": "cos-x/t", "at": "2026-11-01T00:00:00Z", "gen": "inv_old",
                             "phase": "offered", "tried": []}}
        ingress.request(ingress.admin_url() + "/services/PR/state", {"object_key": url, "new_state": {
            k: list(json.dumps(v).encode()) for k, v in state.items()}}, method="POST", timeout=10)
        self.live(215, 1)
        self.observe(215)
        [got] = self.sends(215)
        self.assertTrue(got.startswith("send a215/s1 WAKE old\nYou own this wake."), got)
        st = self.state(215)
        self.assertEqual([(x["owner"], x["conv"], x["via"]) for x in st["subscribers"]],
                         [(conv(215, 1), conv(215, 1), "push")], "read as its conversation's, the binding dropped")
        self.assertEqual((st["owner"], st["pending"]["to"], st["pending"]["phase"]), (conv(215, 1), conv(215, 1), "delivered"))
        self.assertEqual(self.call(215, "session", {"conv": conv(215, 1), "live": False}), {"changed": True, "packet": None})
        self.assertEqual(self.statuses(215), [("1", "offline", "session ended")])


@unittest.skipIf(durable_harness.skip_reason(), durable_harness.skip_reason())
class DeliverTests(Wakes, unittest.TestCase):
    """Each wake goes to the cos-actions session of its session's machine, which delivers it there and replies."""
    DELIVER_S = "2"

    def reply(self, n, k, result):
        path = self.h.stubs / f"reply-c{n}-{k}"
        path.write_text(result) if result else path.unlink()

    def test_a_live_session_gets_its_wake_from_its_machines_host(self):
        self.subscribe(401, 1, 2)
        s = self.observe(401)
        [got] = self.deliveries(401)
        req = got["request"]
        self.assertEqual((got["to"], got["args"], got["reply"]["result"]), ("me/cos-actions", ["send", "me/cos-actions"],
                                                                              "delivered"))
        self.assertEqual({k: v for k, v in req.items() if k not in ("id", "packet", "reply")},
                         {"conv": conv(401, 1), "pane": "block:401-1", "cwd": "/w/401/1", "resume": True})
        self.assertTrue(req["reply"].startswith("sign_"), req["reply"])
        self.assertTrue(req["packet"].startswith("WAKE ci-failed · PR #401"), req["packet"])
        self.assertIn("You own this wake. Next if you don't answer: a401/s2.", req["packet"])
        self.assertEqual(self.sends(401), [f"send a401/s1 {req['packet']}\n"])
        st = self.state(401)
        self.assertEqual((st["owner"], st["pending"]["phase"]), (conv(401, 1), "delivered"))
        self.assertEqual(self.owner(401, 1)["delivery"]["result"], "delivered")
        self.assertEqual(self.owner(401, 1)["wake"]["key"], s["wake_key"])
        time.sleep(int(self.DELIVER_S) + 1)
        self.observe(401, "c2")
        self.assertEqual((len(self.deliveries(401)), len(self.sends(401))), (1, 1), "a delivered wake is never sent again")

    def test_a_gone_session_is_resumed_with_its_wake_and_owns_it(self):
        self.subscribe(402, 1, 2)
        self.live(402, 1, live=False)
        self.flag("resume-c402-1")
        self.observe(402)
        [got] = self.deliveries(402)
        self.assertEqual((got["request"]["conv"], got["request"]["resume"], got["reply"]["result"]),
                         (conv(402, 1), True, "resumed"))
        self.assertEqual(self.sends(402), [], "a resumed session gets the packet as its prompt, not a Reason send")
        st = self.state(402)
        self.assertEqual((st["owner"], st["pending"]["to"], st["pending"]["phase"]), (conv(402, 1),) * 2 + ("delivered",))
        self.assertEqual(self.statuses(402), [("1", "active", None), ("2", "active", None)])
        self.assertEqual(self.owner(402, 1)["delivery"]["result"], "resumed")
        # Its resume's SessionStart hook finds the wake it started with: printed too, it would come twice.
        self.assertEqual(self.call(402, "session", {"conv": conv(402, 1), "live": True, "person": "me",
                                                    "pane": "block:new", "cwd": "/w/402/1"}),
                         {"changed": True, "packet": None})

    def test_a_failed_delivery_goes_to_the_next_candidate(self):
        self.subscribe(403, 1, 2)
        self.reply(403, 1, "failed")
        self.observe(403)
        self.assertEqual([(r["request"]["conv"], r["reply"]["result"]) for r in self.deliveries(403)],
                         [(conv(403, 1), "failed"), (conv(403, 2), "delivered")])
        self.assertEqual(self.statuses(403), [("1", "offline", "deliver failed"), ("2", "active", None)])
        self.assertEqual(self.state(403)["owner"], conv(403, 2))

    def test_an_unknown_missing_or_foreign_reply_holds_the_wake_and_retries_it_with_a_new_id(self):
        # busy answers a close_idle request only: to a wake it is no deliver reply.
        for n, result in ((404, "unknown"), (405, "none"), (407, "other-id"), (408, "not-json"), (409, "busy")):
            with self.subTest(result=result):
                self.subscribe(n, 1, 2)
                self.reply(n, 1, result)
                self.observe(n)
                st = self.state(n)
                self.assertEqual([k for k in ("owner", "pending", "missed") if k in st], [])
                self.assertEqual(self.statuses(n), [("1", "active", None), ("2", "active", None)])
                self.assertEqual((self.sends(n), self.owner(n, 1)["delivery"]["result"]), ([], "unknown"))
                self.reply(n, 1, None)
                self.backoff_due(n)
                self.observe(n, "c2")
                first, second = self.deliveries(n)
                self.assertEqual([r["request"]["conv"] for r in (first, second)], [conv(n, 1)] * 2)
                self.assertNotEqual(first["request"]["id"], second["request"]["id"])
                self.assertNotEqual(first["request"]["reply"], second["request"]["reply"])
                self.assertEqual((self.state(n)["owner"], len(self.sends(n))), (conv(n, 1), 1))

    def test_an_end_notice_its_machine_cannot_read_or_never_answers_is_retried_for_that_subscriber_only(self):
        self.subscribe(410, 1, 2, 3, 4)
        self.reply(410, 2, "unknown")
        self.reply(410, 3, "none")
        self.reply(410, 4, "busy")  # no deliver reply to an end notice
        self.observe(410, state="CLOSED", flags=())
        self.assertEqual(list(self.state(410)["told"]), [conv(410, 1)])
        self.assertNotIn("ended", self.state(410))
        for k in (2, 3, 4):
            self.reply(410, k, None)
        self.observe(410, "c2", state="CLOSED", flags=())
        got = [(r["request"]["conv"][-1], r["reply"]["result"]) for r in self.deliveries(410)]
        self.assertEqual((sorted(got[:4]), sorted(got[4:])),
                         ([("1", "delivered"), ("2", "unknown"), ("3", "none"), ("4", "busy")],
                          [("2", "delivered"), ("3", "delivered"), ("4", "delivered")]))
        self.assertEqual(sorted(self.state(410)["told"]), [conv(410, k) for k in (1, 2, 3, 4)])
        self.assertIn("ended", self.state(410))

    def test_an_end_notice_to_a_gone_session_resumes_nothing_and_is_given_up(self):
        self.subscribe(411, 1)
        self.call(411, "subscribe", {"sub": sub(411, 2, address="", via="push")})
        self.flag("resume-c411-2")
        self.observe(411, state="MERGED", flags=())
        got = {r["request"]["conv"]: (r["request"]["resume"], r["request"].get("fyi"), r["reply"]["result"])
               for r in self.deliveries(411)}
        self.assertEqual(got, {conv(411, 1): (False, URL.format(411), "delivered"),
                               conv(411, 2): (False, URL.format(411), "failed")})
        self.assertEqual([e.split()[1] for e in self.sends(411)], ["a411/s1"])
        self.assertIn("ended", self.state(411))
        self.observe(411, "c2", state="MERGED", flags=())
        self.assertEqual(len(self.deliveries(411)), 2)

    def test_an_earlier_builds_entry_with_no_person_is_woken_on_its_addresss_machine(self):
        (self.h.stubs / "who-c412-1.json").write_text(json.dumps({"person": "far", "sessions": [
            {"is_me": True, "status": "online", "address": "far/s1", "since": 1}]}))
        self.call(412, "subscribe", {"sub": sub(412, 1, person="", pane="", cwd="", address="far/s1")})
        self.observe(412)
        [got] = self.deliveries(412)
        self.assertEqual((got["to"], got["request"]["cwd"], got["reply"]["result"]),
                         ("far/cos-actions", "/w/412/1", "delivered"))
        self.assertEqual(self.state(412)["owner"], conv(412, 1))
        self.observe(412, "c2", state="MERGED", flags=())
        self.assertEqual([(r["to"], r["reply"]["result"]) for r in self.deliveries(412)][1:],
                         [("far/cos-actions", "delivered")], "its end notice too")


NOTHING = {"owed": [], "reason": None}
STOP_AGAIN = ('If you already handled it on GitHub, stop again; otherwise push once, or answer with cos ack <PR url> '
              '"<why>" (--ask to put a question to your human), then stop.')


class Stops(Wakes):
    """Owner.stop, the Stop hook's question: which wakes does this session leave unanswered?"""

    def stop(self, n, k):
        return self.h.call("Owner", conv(n, k), "stop")

    def owed(self, *wakes):
        return [{"pr": URL.format(n), "key": s["wake_key"], "flags": s["flags"]} for n, s in wakes]


@unittest.skipIf(durable_harness.skip_reason(), durable_harness.skip_reason())
class StopGateTests(Stops, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        machine_json(cls.h, stop_gate="block")

    def test_a_delivered_unanswered_wake_is_owed_once_per_key_with_the_reason(self):
        self.subscribe(501, 1, push={"sha": "c0", "at": 5})
        s = self.observe(501)
        got = self.stop(501, 1)
        self.assertEqual(got["owed"], self.owed((501, s)), "a push older than the offer does not answer it")
        lines = got["reason"].split("\n")
        self.assertEqual(len(lines), 2, got["reason"])
        self.assertIn(f"{URL.format(501)} (ci-failed)", lines[0])
        self.assertIn("above", lines[0])
        self.assertEqual(lines[1], STOP_AGAIN)
        self.assertEqual([line for line in lines if actions.WAKE.search(line)], [], "no second WAKE receipt")
        self.assertNotIn("failed: unit", got["reason"], "the packet is not repeated")
        self.assertEqual(self.stop(501, 1), NOTHING)
        s = self.observe(501, "c2", sha="bbbbbbb2")
        self.assertEqual(self.stop(501, 1)["owed"], self.owed((501, s)), "a new wake key is owed again")

    def test_a_stop_hook_run_twice_at_once_refuses_the_stop_once(self):
        self.subscribe(520, 1)
        s = self.observe(520)
        first, second = hook_twice(self.h, "Stop", 520, 1, stop_hook_active=False)
        self.assertEqual(first, "")
        self.assertEqual(json.loads(second)["decision"], "block")
        rows = [json.loads(r) for r in (Path(self.h.env["COS_STATE"]) / ".sessions" / "stops.jsonl").read_text().splitlines()]
        self.assertEqual([r["key"] for r in rows if r["conv"] == conv(520, 1)], [s["wake_key"]])

    def test_a_wake_a_hook_gave_up_on_is_owed_again_and_one_it_recorded_is_not(self):
        self.subscribe(521, 1)
        s = self.observe(521)
        stop = lambda *seen: self.h.call("Owner", conv(521, 1), "stop", {"seen": [{"pr": URL.format(n), "key": k}
                                                                                 for n, k in seen]})
        self.assertEqual(stop()["owed"], self.owed((521, s)))
        self.assertEqual(stop()["owed"], self.owed((521, s)), "the hook that asked recorded no row: owed again")
        self.assertEqual(stop((522, s["wake_key"]))["owed"], self.owed((521, s)), "the same key on another PR")
        self.assertEqual(stop((521, "other"), (521, s["wake_key"])), NOTHING)

    def test_a_push_that_acks_the_wake_leaves_nothing_owed(self):
        self.subscribe(502, 1)
        self.observe(502)
        self.call(502, "subscribe", {"sub": sub(502, 1, push={"sha": "c1", "at": int(time.time())})})
        self.assertNotIn("pending", self.state(502))
        self.assertEqual(self.stop(502, 1), NOTHING)

    def test_a_pr_read_healthy_after_its_wake_leaves_nothing_owed(self):
        self.subscribe(503, 1)
        self.observe(503)
        self.observe(503, "c2", flags=())
        self.assertEqual(self.stop(503, 1), NOTHING)

    def test_a_wake_the_prs_read_moved_past_is_not_owed(self):
        self.subscribe(511, 1)
        self.observe(511)
        self.observe(511, "c2", flags=("ci-failed", "conflict"))
        self.observe(511, "c3")
        self.assertNotEqual(self.state(511)["pending"]["key"], self.state(511)["last"]["wake_key"])
        self.assertEqual(self.stop(511, 1), NOTHING)

    def test_an_acked_wake_leaves_nothing_owed_and_the_next_one_is(self):
        self.subscribe(512, 1)
        self.observe(512)
        self.assertTrue(self.ack(512, 1)["acked"])
        self.assertEqual(self.stop(512, 1), NOTHING)
        s = self.observe(512, "c2", sha="bbbbbbb2")
        self.assertEqual(self.stop(512, 1)["owed"], self.owed((512, s)))

    def test_a_session_that_unwatched_owes_nothing(self):
        self.subscribe(504, 1)
        self.observe(504)
        self.call(504, "decline", {"conv": conv(504, 1)})
        self.assertEqual(self.state(504)["pending"]["to"], conv(504, 1), "decline leaves the pending wake")
        self.assertEqual(self.stop(504, 1), NOTHING)

    def test_a_wake_another_session_took_is_owed_by_that_session_alone(self):
        self.subscribe(505, 1, 2)
        s = self.observe(505)
        self.call(505, "subscribe", {"sub": sub(505, 2), "take": True})
        self.assertEqual(self.stop(505, 1), NOTHING)
        self.assertEqual(self.stop(505, 2)["owed"], self.owed((505, s)))

    def test_a_wake_still_offered_is_not_owed_and_one_with_no_phase_is(self):
        self.subscribe(506, 1)
        s = self.observe(506)
        self.put(506, lambda st: st["pending"].update(phase="offered"))
        self.assertEqual(self.stop(506, 1), NOTHING)
        self.put(506, lambda st: st["pending"].pop("phase"))
        self.assertEqual(self.stop(506, 1)["owed"], self.owed((506, s)), "an earlier build's pending was delivered")

    def test_a_push_while_the_wake_was_offered_answers_it(self):
        self.subscribe(507, 1)
        self.observe(507)
        self.put(507, lambda st: st["pending"].update(phase="offered"))
        self.call(507, "subscribe", {"sub": sub(507, 1, push={"sha": "c1", "at": int(time.time()) + 1})})
        self.assertIn("pending", self.state(507), "a push while offered cannot ack")
        self.put(507, lambda st: st["pending"].update(phase="delivered"))
        self.assertEqual(self.stop(507, 1), NOTHING)

    def test_two_owed_prs_come_back_in_one_reply(self):
        both = {"conv": "claude-code:both", "address": "a/both", "worktree": "/w/both", "via": "push", "person": "me"}
        (self.h.stubs / "who-both.json").write_text(json.dumps({"person": "me", "sessions": [
            {"is_me": True, "status": "online", "address": "a/both", "since": 1}]}))
        for n in (508, 509):
            self.call(n, "subscribe", {"sub": both})
        a, b = self.observe(508), self.observe(509, flags=("review-threads", "pr-comments"), threads=[THREAD],
                                                comments=[COMMENT])
        got = self.h.call("Owner", "claude-code:both", "stop")
        self.assertEqual(sorted(got["owed"], key=lambda o: o["pr"]), self.owed((508, a), (509, b)))
        head, again = got["reason"].split("\n")
        self.assertIn(f"{URL.format(508)} (ci-failed)", head)
        self.assertIn(f"{URL.format(509)} (review-threads+pr-comments)", head)
        self.assertEqual(again, STOP_AGAIN)


@unittest.skipIf(durable_harness.skip_reason(), durable_harness.skip_reason())
class StopRecordTests(Stops, unittest.TestCase):
    def test_only_machine_json_at_block_refuses_and_each_stop_reads_it(self):
        self.subscribe(510, 1)
        for n, gate in enumerate((False, None, "off", "block", "off"), 1):
            with self.subTest(stop_gate=gate):
                if gate is False:
                    (Path(self.h.env["COS_STATE"]) / "machine.json").unlink(missing_ok=True)
                else:
                    machine_json(self.h, **({"stop_gate": gate} if gate else {}))
                s = self.observe(510, f"c{n}", sha=f"aaaaaaa{n}")
                got = self.stop(510, 1)
                self.assertEqual(got["owed"], self.owed((510, s)))
                self.assertEqual(got["reason"] and got["reason"].split("\n")[1],
                                 STOP_AGAIN if gate == "block" else None)
                self.assertEqual(self.stop(510, 1), NOTHING, "once per wake key")


UNIT, E2E = {"name": "unit", "url": ""}, {"name": "e2e", "url": ""}
THREAD = {"id": "T1", "seen": "", "path": "a.py", "line": 3, "author": "rev", "body": "rename this", "url": "u1"}
COMMENT = {"kind": "comment", "id": "C1", "author": "rev", "body": "and add a test", "url": "u2", "bot": False}


class SettleRuleTests(unittest.TestCase):
    def due(self, seen, now, flags=("ci-failed",), pending=()):
        return prstate.wake_due(pr_state(1, flags=flags, checks={"failed": [UNIT], "pending": list(pending)}), seen, now)

    def test_a_new_key_waits_for_one_confirming_read(self):
        due, record = self.due(None, 1000)
        self.assertEqual((due, record), (False, {"key": pr_state(1)["wake_key"], "first_seen": 1000}))
        self.assertEqual(self.due(record, 1060), (True, record))

    def test_another_key_needs_its_own_confirming_read_but_keeps_the_cap(self):
        _, record = self.due(None, 1000)
        due, record = self.due(record, 1060, flags=("ci-failed", "pr-comments"))
        self.assertEqual((due, record["first_seen"]), (False, 1000))
        self.assertEqual(self.due(dict(record, key="changed again"), 1000 + 600, flags=("ci-failed", "pr-comments"))[0],
                         True)

    def test_pending_checks_hold_a_seen_key_until_the_cap(self):
        _, record = self.due(None, 1000, pending=["e2e"])
        self.assertEqual(self.due(record, 1060, pending=["e2e"])[0], False)
        self.assertEqual(self.due(record, 1000 + 599, pending=["e2e"])[0], False)
        self.assertEqual(self.due(record, 1000 + 600, pending=["e2e"])[0], True)
        self.assertEqual(self.due({"key": record["key"], "first_seen": 1000}, 1060)[0], True)

    def test_a_check_that_fails_as_the_others_finish_is_the_same_burst(self):
        _, record = self.due(None, 1000, pending=["e2e"])
        both = pr_state(1, checks={"failed": [UNIT, E2E], "pending": []})
        self.assertNotEqual(both["wake_key"], record["key"], "which checks failed is in the key")
        self.assertEqual(prstate.wake_due(both, record, 1060), (True, {"key": both["wake_key"], "first_seen": 1000}))

    def test_a_rollup_still_pending_counts_as_pending(self):
        s = pr_state(1, checks={"rollup": "PENDING", "failed": [], "pending": []})
        _, record = prstate.wake_due(s, None, 1000)
        self.assertEqual(prstate.wake_due(s, record, 1060)[0], False)

    def test_a_conflict_alone_is_due_at_once(self):
        self.assertEqual(self.due(None, 1000, flags=("conflict",), pending=["e2e"])[0], True)
        self.assertEqual(self.due(None, 1000, flags=("conflict", "ci-failed"))[0], False)


@unittest.skipIf(durable_harness.skip_reason(), durable_harness.skip_reason())
class SettleTests(Wakes, unittest.TestCase):
    ACK_S = ACK_NEVER_FIRES_S
    SETTLE_MIN = "0.1"

    def test_a_burst_across_two_reads_is_one_wake(self):
        self.subscribe(201, 1)
        self.observe(201, "c1", flags=("review-threads",), threads=[THREAD])
        burst = {"flags": ("review-threads", "pr-comments"), "threads": [THREAD], "comments": [COMMENT]}
        self.observe(201, "c2", **burst)
        self.assertEqual(self.sends(201), [])
        self.observe(201, "c3", **burst)
        got = self.sends(201)
        self.assertEqual(len(got), 1)
        self.assertTrue(got[0].startswith("send a201/s1 WAKE review-threads+pr-comments · PR #201"), got[0])
        self.assertIn("rename this", got[0])
        self.assertIn("and add a test", got[0])
        self.observe(201, "c4", **burst)
        self.assertEqual(len(self.sends(201)), 1)

    def test_ci_failed_waits_for_running_checks_and_names_every_failure(self):
        self.subscribe(202, 1)
        running = {"rollup": "FAILURE", "failed": [UNIT], "pending": ["e2e"], "pass": 0}
        self.observe(202, "c1", checks=running)
        self.observe(202, "c2", checks=running)
        self.assertEqual(self.sends(202), [])
        self.observe(202, "c3", checks={"rollup": "FAILURE", "failed": [UNIT, E2E], "pending": [], "pass": 0})
        got = self.sends(202)
        self.assertEqual(len(got), 1)
        self.assertIn("\nfailed: unit\n", got[0])
        self.assertIn("\nfailed: e2e\n", got[0])

    def test_a_hung_check_holds_the_wake_only_until_the_cap(self):
        self.subscribe(203, 1)
        hung = {"rollup": "FAILURE", "failed": [UNIT], "pending": ["e2e"], "pass": 0}
        self.observe(203, "c1", checks=hung)
        self.observe(203, "c2", checks=hung)
        self.assertEqual(self.sends(203), [])
        time.sleep(6.5)
        self.observe(203, "c3", checks=hung)
        self.assertEqual(len(self.sends(203)), 1)

    def test_a_conflict_alone_wakes_at_once(self):
        self.subscribe(204, 1)
        self.observe(204, flags=("conflict",), checks={"failed": [], "pending": ["e2e"]})
        got = self.sends(204)
        self.assertEqual(len(got), 1)
        self.assertTrue(got[0].startswith("send a204/s1 WAKE conflict · PR #204"), got[0])

    def test_a_sessions_settle_is_kept_until_delivery_so_the_read_after_a_failed_one_is_due_at_once(self):
        self.subscribe(206, 1)
        self.flag("fail-a206_s1")
        self.observe(206, "c1")
        self.observe(206, "c2")
        self.assertEqual(self.statuses(206), [("1", "offline", "deliver failed")])
        self.flag("fail-a206_s1", False)
        self.backoff_due(206)
        self.observe(206, "c3")
        self.assertEqual([e.split()[1] for e in self.sends(206) if not e.startswith("send --notify")],
                         ["a206/s1", "a206/s1"])
        self.assertEqual(self.state(206)["owner"], conv(206, 1))


@unittest.skipIf(durable_harness.skip_reason(), durable_harness.skip_reason())
class SettleAckTests(Wakes, unittest.TestCase):
    ACK_S = "3"
    SETTLE_MIN = "0.2"

    def test_a_new_key_held_to_settle_retires_the_pending_wake_so_its_timer_fails_nobody_over(self):
        self.subscribe(205, 1, 2)
        self.observe(205, "c1", flags=("conflict",))
        self.assertEqual(self.state(205)["pending"]["to"], conv(205, 1))
        self.observe(205, "c2", checks={"rollup": "FAILURE", "failed": [UNIT], "pending": ["e2e"], "pass": 0})
        self.settled(205, 1)
        self.assertEqual((self.statuses(205), len(self.sends(205))), ([("1", "active", None), ("2", "active", None)], 1))


@unittest.skipIf(durable_harness.skip_reason(), durable_harness.skip_reason())
class BranchPushTests(Wakes, unittest.TestCase):
    """No tick after the first, so only Branch.subscribe can carry a push to the PR."""
    ACK_S, POLL_S = "3", "3600"

    def push(self, n, k, sha, at, branch="feat"):
        self.live(n, k)
        self.h.call("Branch", f"o/r {branch}", "subscribe", {"sub": sub(n, k, via="push", push={"sha": sha, "at": at})})

    def promote(self, n, branch="feat"):
        self.h.call("Branch", f"o/r {branch}", "promote", {"url": URL.format(n)})

    def test_the_owners_push_on_a_promoted_branch_acks_its_wake_with_no_tick(self):
        self.push(301, 1, "p1", 10)
        self.push(301, 2, "p1", 9)
        self.promote(301)
        wait_until(lambda: len(self.state(301).get("subscribers", [])) == 2)
        self.observe(301)
        self.assertEqual(self.state(301)["pending"]["to"], conv(301, 1))
        self.push(301, 1, "p2", 20)
        self.settled(301, 1)
        st = self.state(301)
        self.assertEqual(self.statuses(301), [("1", "active", None), ("2", "active", None)])
        self.assertEqual(("pending" in st, st["owner"], st["subscribers"][0]["push"], len(self.sends(301))),
                         (False, conv(301, 1), {"sha": "p2", "at": 20}, 1))

    def test_a_push_forwarded_to_an_open_pr_still_waits_on_the_branch_for_the_poller(self):
        # The PR may have merged on GitHub with no read yet, and the branch been reused: the poller must still see it.
        self.push(305, 1, "s1", 10, branch="unseen")
        self.promote(305, branch="unseen")
        wait_until(lambda: self.state(305).get("subscribers"))
        self.push(305, 1, "s2", 20, branch="unseen")
        self.assertEqual(self.state(305)["subscribers"][0]["push"], {"sha": "s2", "at": 20})
        self.assertEqual([s["push"] for s in self.h.state("Branch", "o/r unseen")["subscribers"]],
                         [{"sha": "s2", "at": 20}])
        wait_until(lambda: "https://github.com/o/r/tree/unseen" in self.h.state("Poller", "o").get("keys", []))
        self.promote(306, branch="unseen")
        wait_until(lambda: self.state(306).get("subscribers"))
        self.assertEqual(self.state(306)["subscribers"][0]["push"], {"sha": "s2", "at": 20})

    def test_a_push_after_the_pr_ended_stays_on_the_branch_for_its_next_pr(self):
        self.push(302, 1, "q1", 10, branch="reuse")
        self.promote(302, branch="reuse")
        wait_until(lambda: self.state(302).get("subscribers"))
        self.observe(302, state="MERGED", flags=())
        self.assertIn("ended", self.state(302))
        self.push(302, 1, "q2", 20, branch="reuse")
        self.assertEqual(self.state(302)["subscribers"][0]["push"], {"sha": "q1", "at": 10})
        self.assertEqual([s["push"] for s in self.h.state("Branch", "o/r reuse")["subscribers"]],
                         [{"sha": "q2", "at": 20}])
        wait_until(lambda: "https://github.com/o/r/tree/reuse" in self.h.state("Poller", "o").get("keys", []))
        self.promote(303, branch="reuse")
        wait_until(lambda: self.state(303).get("subscribers"))
        self.assertEqual(self.state(303)["subscribers"][0]["push"], {"sha": "q2", "at": 20})

    def test_prune_clears_a_promoted_branch_a_week_after_its_last_push(self):
        self.push(304, 1, "r1", 100, branch="idle")
        self.promote(304, branch="idle")
        wait_until(lambda: self.state(304).get("subscribers"))
        self.h.wait_completed(self.h.send("Branch", "o/r idle", "prune"))
        self.assertEqual(self.h.state("Branch", "o/r idle"), {})
        self.push(304, 1, "r2", 200, branch="idle")
        self.assertEqual(self.state(304)["subscribers"][0]["push"], {"sha": "r1", "at": 100})


# #288 at 0f1d584a: green, mergeable, no review required, and one bot review that found nothing, its body unanswered.
REVIEW = {"kind": "review", "id": "R1", "author": "cubic-dev-ai", "body": "No issues found", "url": "u3", "bot": True}
NO_FINDINGS = {"flags": ("pr-comments",), "review": "NONE", "comments": [REVIEW]}


@unittest.skipIf(durable_harness.skip_reason(), durable_harness.skip_reason())
class AckAnswersCommentsTests(Wakes, unittest.TestCase):
    """cos ack answers the PR comments its wake named, at that head: they leave the state, and nothing else does."""

    def wakes(self, n):
        return [e for e in self.sends(n) if not e.startswith("send --notify")]

    def acked(self, n, k=1, **kw):
        """PR n read with kw, its wake acked by session k, then read again: its PR object's state."""
        self.observe(n, "c1", **kw)
        self.assertEqual(self.ack(n, k)["acked"], k == 1)
        self.observe(n, "c2", **kw)
        return self.state(n)

    def test_an_ack_answers_its_wakes_comments_so_the_pr_reads_ready_and_reaches_the_queue(self):
        self.subscribe(230, 1)
        st = self.acked(230, **NO_FINDINGS)
        self.assertEqual({k: st["last"][k] for k in ("flags", "ready", "next", "comments")},
                         {"flags": [], "ready": True, "next": "human merges", "comments": [REVIEW]})
        self.assertEqual(st["last"]["acked"], [dict(REVIEW, reason="nothing to push")])
        self.assertNotIn("flags_since", st["last"])
        [item] = [i for i in review_queue.watch_items(ingress.objects("PR")) if i["pr"] == URL.format(230)]
        self.assertEqual((item["kind"], item["sha"], item["status"]["status"]), ("ready", "aaaaaaa1", "ok"))
        self.assertEqual(len(self.wakes(230)), 1)
        self.assertIn("is ready to merge", self.popups(230)[0])

    def test_a_comment_after_the_ack_flags_the_pr_and_wakes_its_session_again(self):
        self.subscribe(231, 1)
        self.acked(231, **NO_FINDINGS)
        self.observe(231, "c3", **dict(NO_FINDINGS, comments=[COMMENT, REVIEW]))
        st = self.state(231)
        self.assertEqual((st["last"]["flags"], prstate.unacked(st["last"]), st["last"]["ready"], "ready" in st),
                         (["pr-comments"], [COMMENT], False, False))
        first, again = self.wakes(231)
        self.assertIn("review: cubic-dev-ai: No issues found", first)
        self.assertIn("comment: rev: and add a test", again)
        self.assertNotIn("No issues found", again)

    def test_an_ack_at_one_head_answers_nothing_at_the_next(self):
        self.subscribe(232, 1)
        self.acked(232, **NO_FINDINGS)
        self.observe(232, "c3", sha="bbbbbbb2", **NO_FINDINGS)
        st = self.state(232)
        self.assertEqual((st["last"]["flags"], st["last"]["comments"], st["last"]["acked"], "ready" in st),
                         (["pr-comments"], [REVIEW], [], False))
        self.assertEqual(len(self.wakes(232)), 2)

    def test_an_ack_clears_no_other_flag_alone_or_beside_comments(self):
        for n, flags in enumerate([(f,) for f in prstate.FLAGS[:4]] + [(f, "pr-comments") for f in prstate.FLAGS[:4]],
                                  start=233):
            with self.subTest(flags=flags):
                self.subscribe(n, 1)
                st = self.acked(n, **dict(NO_FINDINGS, flags=flags, comments=[REVIEW] if "pr-comments" in flags else []))
                self.assertEqual((st["last"]["flags"], st["last"]["ready"], "ready" in st), ([flags[0]], False, False))

    def test_an_ack_of_a_mixed_wake_wakes_its_session_once_more_with_the_flags_left(self):
        self.subscribe(244, 1)
        st = self.acked(244, **dict(NO_FINDINGS, flags=("ci-failed", "pr-comments")))
        self.assertEqual(st["last"]["flags"], ["ci-failed"])
        first, again = self.wakes(244)
        self.assertTrue(first.startswith("send a244/s1 WAKE ci-failed+pr-comments · PR #244"), first)
        self.assertTrue(again.startswith("send a244/s1 WAKE ci-failed · PR #244"), again)
        self.assertTrue(self.ack(244, 1)["acked"])
        self.observe(244, "c3", **dict(NO_FINDINGS, flags=("ci-failed", "pr-comments")))
        self.assertEqual(len(self.wakes(244)), 2, "the second ack answers the rest")

    def test_an_ack_of_a_mixed_wake_leaves_a_state_that_already_woke_its_session_at_this_head_quiet(self):
        self.subscribe(245, 1)
        ci = dict(NO_FINDINGS, flags=("ci-failed",), comments=[])
        self.observe(245, "c0", **ci)
        st = self.acked(245, **dict(NO_FINDINGS, flags=("ci-failed", "pr-comments")))
        self.assertEqual(st["last"]["flags"], ["ci-failed"])
        self.assertEqual([w.split(" · ")[0] for w in self.wakes(245)],
                         ["send a245/s1 WAKE ci-failed", "send a245/s1 WAKE ci-failed+pr-comments"])

    def test_an_ack_pr_ack_refuses_answers_nothing(self):
        self.subscribe(241, 1, 2)
        st = self.acked(241, k=2, **NO_FINDINGS)
        self.assertEqual((st["last"]["flags"], st["last"]["acked"], "acks" in st, "ready" in st),
                         (["pr-comments"], [], False, False))

    def test_doctors_stuck_bound_skips_a_pr_whose_comments_were_acked(self):
        # #280: a bot's review body flagged it, and nothing its lead could push would clear that.
        hour_ago = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 3600))
        for n in (242, 243):
            self.subscribe(n, 1)
            self.observe(n, "c1", **NO_FINDINGS)
            self.put(n, lambda st: st["last"].update(flags_since=hour_ago))
        self.assertTrue(self.ack(242, 1)["acked"])
        for n in (242, 243):
            self.observe(n, "c2", **NO_FINDINGS)
        objects = ingress.objects("PR")
        reads = [("/s/cos-b", {"id": f"t{n}", "fields": {"pr": URL.format(n)}}, board.last(objects, URL.format(n)))
                 for n in (242, 243)]
        with mock.patch.object(effects, "live_workers", return_value=[]):
            self.assertEqual(list(cli._stuck(reads, objects, time.time())), [cli._stuck_key(URL.format(243), "aaaaaaa1")])


class AckRuleTests(unittest.TestCase):
    """prstate's rule, as every surface derives a state: PR.observe, cos board --live and cos pr."""

    def row(self, key, reason="no findings"):
        return {"key": key, "conv": conv(1, 1), "reason": reason, "ask": False, "popped": None, "at": "t"}

    def test_an_ack_row_answers_the_comments_its_key_names_at_its_head(self):
        facts = pr_facts(1, **dict(NO_FINDINGS, comments=[COMMENT, REVIEW]))
        key = prstate.derive(facts, {}, 0)["wake_key"]
        for acks, flags, left in (([self.row(key)], [], []),
                                  ([self.row(key.replace("/r:R1", ""))], ["pr-comments"], [REVIEW]),
                                  ([self.row("bbbbbbb2" + key[8:])], ["pr-comments"], [COMMENT, REVIEW]),
                                  ([], ["pr-comments"], [COMMENT, REVIEW])):
            with self.subTest(acks=acks):
                s = prstate.derive(facts, prstate.prior(acks=acks), 0)
                self.assertEqual((s["flags"], prstate.unacked(s), s["ready"]), (flags, left, not flags))

    def test_only_rows_at_the_head_that_name_a_comment_answer_it_and_together_they_answer_each_they_name(self):
        facts = pr_facts(1, **dict(NO_FINDINGS, comments=[COMMENT, REVIEW]))
        both = [COMMENT, REVIEW]
        for acks, left in ((["aaaaaaa1/pr-comments//r:R1", {"key": 7}, {"reason": "x"}, None], both),  # not rows
                           ([{"key": "aaaaaaa1/pr-comments//r:R1"}, self.row("aaaaaaa1/pr-comments//c:C1", " ")],
                            both),  # no reason
                           ([self.row("aaaaaaa1/pr-comments/r:R1"), self.row("aaaaaaa1/ci-failed//c:C1")],
                            both),  # no wake key: a token in its threads, a token with no pr-comments flag
                           ([self.row("aaaaaaa1/ci-failed//")], both),  # a wake that named no comment
                           ([self.row("aaaaaaa1/conflict+pr-comments//" + "b" * 40 + "/r:R1")], [COMMENT]),
                           ([self.row("aaaaaaa1/conflict+pr-comments//r:R1")], both),  # R1 in the base's place
                           ([self.row("aaaaaaa1/ci-failed+pr-comments//ci:0123456789ab/r:R1")], [COMMENT]),
                           ([self.row("aaaaaaa1/ci-failed+pr-comments//r:R1")], [COMMENT]),  # as an earlier build wrote it
                           ([self.row("aaaaaaa1/conflict+ci-failed+pr-comments//" + "b" * 40 + "/ci:0123456789ab/r:R1")],
                            [COMMENT]),
                           ([self.row("aaaaaaa1/pr-comments//ci:0123456789ab/r:R1"),  # failed checks with no ci-failed flag
                             self.row("aaaaaaa1/ci-failed+pr-comments//ci:0123456789AB/r:R1"),  # no digest wake_key writes
                             self.row("aaaaaaa1/conflict+ci-failed+pr-comments//ci:0123456789ab/" + "b" * 40 + "/r:R1")],
                            both),  # the failed checks before the base
                           ([self.row("aaaaaaa1/pr-comments//r:R1/x"), self.row("aaaaaaa1/pr-comments//r:R1/c:"),
                             self.row("aaaaaaa1/conflict+pr-comments//c:C1/r:R1"),
                             self.row("aaaaaaa1/pr-comments++//r:R1"), self.row("aaaaaaa1/pr-comments+ci-failed//r:R1"),
                             self.row("aaaaaaa1/pr-comments/c:C1/r:R1"), self.row("aaaaaaa1/pr-comments/T1/r:R1"),
                             self.row("aaaaaaa1/ci-failed+ci-failed+pr-comments//r:R1")], both),  # no key wake_key writes
                           ([self.row("aaaaaaa1/review-threads+pr-comments/thread:42/r:R1")], [COMMENT]),
                           ([self.row("aaaaaaa1/review-threads+pr-comments//r:R1")], [COMMENT]),  # a thread with no id
                           ([self.row("aaaaaaa1/conflict+pr-comments//" + "Ab" * 20 + "/r:R1")], [COMMENT]),
                           ([self.row("aaaaaaa1/conflict+pr-comments///r:R1")], [COMMENT]),  # an empty base
                           ([self.row("aaaaaaa1/pr-comments//r:R1"), self.row("aaaaaaa1/pr-comments//c:C1")], []),
                           ([self.row("aaaaaaa1/pr-comments//c:C1/r:R1")] + [self.row("aaaaaaa1/x//")] * 19, []),
                           ([self.row("aaaaaaa1/x//")] * 20, both)):  # PR.ack keeps the last 20: one trimmed is gone
            with self.subTest(acks=acks):
                s = prstate.derive(facts, prstate.prior(acks=acks), 0)
                self.assertEqual((prstate.unacked(s), s["comments"]), (left, both))

    def test_every_key_wake_key_writes_for_comments_answers_them(self):
        for n in range(16):
            flags = tuple(f for i, f in enumerate(prstate.FLAGS[:4]) if n >> i & 1) + ("pr-comments",)
            with self.subTest(flags=flags):
                facts = pr_facts(1, **dict(NO_FINDINGS, flags=flags, comments=[COMMENT, REVIEW]))
                s = prstate.derive(facts, {}, 0)
                self.assertEqual(s["flags"], list(flags))
                acked = prstate.derive(facts, prstate.prior(acks=[self.row(s["wake_key"])]), 0)
                self.assertEqual((prstate.unacked(acked), acked["flags"]), ([], list(flags[:-1])))

    def test_cos_pr_shows_the_ack_that_answered_the_comments(self):
        facts = pr_facts(1, **NO_FINDINGS)
        s = prstate.derive(facts, prstate.prior(acks=[self.row(prstate.derive(facts, {}, 0)["wake_key"])]), 0)
        self.assertIn("\ncomments acked: no findings\nstate: human merges", prstate.show(s, None))
        self.assertNotIn("comments acked", prstate.show(prstate.derive(facts, {}, 0), None))

    def test_a_fresh_read_takes_its_pr_objects_acks_as_its_prior(self):
        facts = pr_facts(1, **NO_FINDINGS)
        objects = {("PR", URL.format(1)): {"acks": [self.row(prstate.derive(facts, {}, 0)["wake_key"])]}}
        for o, flags in ((board.pr_object(objects, URL.format(1)), []), ({}, ["pr-comments"]), (None, ["pr-comments"])):
            self.assertEqual(prstate.derive(facts, prstate.object_prior(o), 0)["flags"], flags)


if __name__ == "__main__":
    unittest.main()
