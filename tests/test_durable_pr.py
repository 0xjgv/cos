import json
import re
import subprocess
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import durable_harness
from durable_harness import ingress, wait_until

from cos.bin import prstate

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cos" / "bin"))
import actions  # noqa: E402

URL = "https://github.com/o/r/pull/{}"


def conv(n, k):
    return f"claude-code:c{n}-{k}"


def sub(n, k, **more):
    return {"conv": conv(n, k), "address": f"a{n}/s{k}", "worktree": f"/w/{n}/{k}", "via": "watch", "person": "me",
            "pane": f"block:{n}-{k}", "cwd": f"/w/{n}/{k}", **more}


def pr_state(n, sha="aaaaaaa1", flags=("ci-failed",), state="OPEN", **more):
    s = {"state": state, "number": n, "title": "t", "url": URL.format(n), "branch": "feat", "base": "main",
         "base_sha": "b" * 40, "sha": sha, "flags": list(flags), "checks": {"failed": [{"name": "unit", "url": ""}]},
         "threads": [], "comments": [], **more}
    s["wake_key"] = prstate.wake_key(s)
    return s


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

    def session(self, n, k, live):
        return self.call(n, "session", {"conv": conv(n, k), "live": live})

    def wait_undelayed(self, n):
        self.h.wait_undelayed(f"PR/{URL.format(n)}/")

    def observe(self, n, cycle="c1", **kw):
        s = pr_state(n, **kw)
        self.h.wait_completed(self.h.send("PR", URL.format(n), "observe", {"s": s, "cycle": cycle},
                                          f"observe:{URL.format(n)}:{cycle}"))
        self.wait_undelayed(n)
        return s

    def owner(self, n, k):
        return self.h.state("Owner", conv(n, k)).get("prs", {}).get(URL.format(n))

    def sends(self, n):
        try:
            log = (self.h.stubs / "reason-network.log").read_text()
        except OSError:
            return []
        url = re.escape(URL.format(n)) + r"(?!\d)"
        return [e for e in re.split(r"^(?=(?:send|who) )", log, flags=re.M) if e.startswith("send ") and re.search(url, e)]

    def deliveries(self, n):
        """Each deliver request a machine's cos-actions got for PR n, with its reply."""
        try:
            rows = [json.loads(line) for line in (self.h.stubs / "deliver.jsonl").read_text().splitlines()]
        except OSError:
            return []
        url = re.escape(URL.format(n)) + r"(?!\d)"
        return [r for r in rows if re.search(url, r["request"].get("packet") or r["request"].get("close") or "")]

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
        self.put(n, lambda st: [b.update(until=0) for r in st["wakes"].values() for b in r["backoff"].values()])

    def wake(self, n, key=None):
        """The record of wake key, else of the current wake; {} when there is none."""
        st = self.state(n)
        return (st.get("wakes") or {}).get(key or ingress.current(st)) or {}

    def armed(self, n):
        """The argument of the ack timer the current wake's delivery armed."""
        st = self.state(n)
        key = ingress.current(st)
        return {"key": key, "to": st["wakes"][key]["to"], "gen": st["wakes"][key]["gen"]}

    def ack(self, n, k, reason="nothing to push", ask=False, idem=None):
        got = self.h.call("PR", URL.format(n), "ack", {"conv": conv(n, k), "reason": reason, "ask": ask}, idem)
        self.wait_undelayed(n)
        return got

    def popups(self, n):
        return [e for e in self.sends(n) if e.startswith("send --notify me ")]

    def unread(self, n, k):
        """k's host replies unknown, so its offers report unread, until the file this returns goes."""
        path = self.h.stubs / f"reply-c{n}-{k}"
        path.write_text("unknown")
        self.addCleanup(path.unlink, missing_ok=True)
        return path

    def missed(self, n, *ks):
        self.subscribe(n, *ks)
        s = self.observe(n)
        self.settled(n, len(ks))
        wait_until(lambda: ingress.missed(self.state(n)))
        return s

    def woken(self, n):
        return [e for e in self.sends(n) if e.startswith(f"send a{n}/")]

    def push(self, n, k, sha, branch=True, at=None):
        """k pushes sha, now unless at: the subscribe Branch.subscribe forwards (branch), else the one Branch.promote
        sends."""
        self.live(n, k)
        self.call(n, "subscribe", {"sub": sub(n, k, push={"sha": sha, "at": at or int(time.time())}), "take": False,
                                   **({"branch": True} if branch else {})})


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
        st, w = self.state(101), self.wake(101)
        self.assertEqual((ingress.current(st), st["owner"], w["phase"], w["to"]),
                         (s["wake_key"], conv(101, 1), "held", conv(101, 1)))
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

    def test_a_failed_send_marks_offline_and_the_second_gets_it(self):
        self.subscribe(103, 1, 2)
        self.flag("fail-a103_s1")
        self.observe(103)
        self.assertEqual([e.split()[1] for e in self.sends(103)], ["a103/s1", "a103/s2"])
        self.assertEqual(self.statuses(103), [("1", "offline", "deliver failed"), ("2", "active", None)])
        self.assertEqual(self.state(103)["owner"], conv(103, 2))
        self.assertIn("Next if you don't answer: none.", self.sends(103)[1])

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
        self.assertEqual(self.wake(123)["phase"], "held")

    def test_a_ledger_subscribe_adds_a_missing_entry_and_changes_no_existing_one(self):
        self.subscribe(126, 1)
        before = self.state(126)["subscribers"]
        late = sub(126, 1, via="ledger", person="other", pane="block:old", cwd="/old", address="")
        self.assertEqual(self.call(126, "subscribe", {"sub": late}), {"changed": False})
        self.assertEqual(self.state(126)["subscribers"], before, "the watchdog's late read never moves a live session")
        self.assertEqual(self.call(126, "subscribe", {"sub": sub(126, 2, via="ledger")}), {"changed": True})
        self.assertEqual([(s["conv"], s["via"]) for s in self.state(126)["subscribers"]],
                         [(conv(126, 1), "watch"), (conv(126, 2), "ledger")])

    def test_a_malformed_wake_key_fails_terminally(self):
        s = pr_state(124)
        s["wake_key"] = "nope"
        with self.assertRaises(durable_harness.ingress.Error):
            self.call(124, "observe", {"s": s, "cycle": "c1"})

    def test_a_subscriber_its_machine_cannot_reach_or_resume_is_offline(self):
        self.subscribe(110, 1)
        self.live(110, 1, live=False)
        self.observe(110)
        self.assertEqual(self.statuses(110), [("1", "offline", "deliver failed")])
        self.assertEqual([e.split()[1] for e in self.sends(110)], ["--notify"])
        self.assertEqual(self.wake(110)["phase"], "missed")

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
        w = self.wake(111, s["wake_key"])
        self.assertEqual((self.state(111)["owner"], w["phase"], w["to"]), (conv(111, 2), "held", conv(111, 2)))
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
        self.assertEqual([e.split()[1] for e in self.woken(134)], ["a134/s2", "a134/s1"])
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

    def test_a_late_end_report_after_the_pr_reopened_ends_nothing(self):
        self.subscribe(293, 1)
        self.flag("slow-a293_s1")
        url = URL.format(293)
        self.h.send("PR", url, "observe", {"s": pr_state(293, state="CLOSED", flags=()), "cycle": "c1"}, f"observe:{url}:c1")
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

    def test_an_answered_key_read_again_is_kept_while_newer_keys_come(self):
        self.subscribe(191, 1)
        shas = [f"{i + 1:08x}" for i in range(20)]
        self.put(191, lambda st: st.update(wakes={pr_state(191, sha=sha)["wake_key"]: {
            "packet": "WAKE", "phase": "answered", "sent": {}, "read": {}, "backoff": {},
            "answered": {"by": conv(191, 1), "how": "ack", "at": 1, "sha": sha}} for sha in shas}))
        self.observe(191, sha=shas[0])
        self.observe(191, "c2", sha="ffffffff")
        self.observe(191, "c3", sha=shas[0])
        self.assertEqual(len(self.deliveries(191)), 1, "the new key alone")
        self.assertEqual(len(self.state(191)["wakes"]), 20)

    def test_an_earlier_builds_current_key_outlives_the_trim_to_20(self):
        shas = [f"{i + 1:08x}" for i in range(21)]
        s = pr_state(192, sha=shas[0])
        self.subscribe(192, 1)
        self.put(192, lambda st: st.update(last=dict(s, read_at="2026-11-01T00:00:00Z"), delivered={
            pr_state(192, sha=sha)["wake_key"]: conv(192, 1) for sha in shas}))
        self.session(192, 1, True)
        self.assertIn(s["wake_key"], list(self.state(192)["wakes"]))
        self.observe(192, sha=shas[0])
        self.assertEqual(self.deliveries(192), [], "the key it delivered is not offered again")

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

    def backoff(self, n, k):
        return self.wake(n).get("backoff", {}).get(conv(n, k))

    def due_now(self, pr, k, **more):
        self.put(pr, lambda st: st["wakes"][ingress.current(st)]["backoff"][conv(pr, k)].update(until=0, **more))

    def test_an_unreachable_target_is_offered_the_wake_again_only_at_its_doubling_backoff(self):
        self.subscribe(501, 1)
        self.live(501, 1, live=False)
        self.observe(501)
        for c in range(2, 6):
            self.observe(501, f"c{c}")
        self.assertEqual(len(self.deliveries(501)), 1)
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

    def test_an_unread_target_backed_off_is_skipped_for_the_next_subscriber(self):
        self.subscribe(502, 1, 2)
        self.unread(502, 1)
        self.observe(502)
        self.assertEqual(self.wake(502)["phase"], "stale", "held for the next read")
        self.observe(502, "c2")
        self.assertEqual([r["request"]["conv"] for r in self.deliveries(502)], [conv(502, 1), conv(502, 2)])
        self.assertEqual(self.state(502)["owner"], conv(502, 2))

    def test_an_unread_target_alone_backed_off_holds_the_wake(self):
        self.subscribe(514, 1)
        self.unread(514, 1)
        self.observe(514)
        self.observe(514, "c2")
        self.assertEqual(([r["request"]["conv"] for r in self.deliveries(514)], self.wake(514)["phase"]),
                         ([conv(514, 1)], "stale"))

    def test_a_reader_backed_off_from_its_wake_back_again_is_not_offered_it_first(self):
        self.subscribe(515, 1)
        self.observe(515)
        self.observe(515, "c2", flags=())
        self.unread(515, 1)
        self.observe(515, "c3")
        self.observe(515, "c4")
        self.assertEqual([r["reply"]["result"] for r in self.deliveries(515)], ["delivered", "unknown"],
                         "inside its ack delay, but backed off")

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
        self.assertEqual([self.wake(505, pr_state(505, sha=sha)["wake_key"])["backoff"][conv(505, 1)]["n"]
                          for sha in ("aaaaaaa1", "bbbbbbb2")], [1, 1], "each key keeps its own backoff")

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
        self.assertEqual(self.wake(508)["phase"], "missed")

    def test_a_wake_key_back_after_another_keeps_its_backoff(self):
        self.subscribe(509, 1)
        self.live(509, 1, live=False)
        s = self.observe(509)
        self.observe(509, "c2", sha="bbbbbbb2")
        self.observe(509, "c3")
        self.assertEqual(len(self.deliveries(509)), 2, "the second key once, the first not again inside its backoff")
        self.assertEqual(self.wake(509, s["wake_key"])["backoff"][conv(509, 1)]["n"], 1)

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
        self.put(513, lambda st: st["wakes"][s["wake_key"]].update(backoff={conv(513, 2): {"n": 3, "until": 2e9}}))
        self.call(513, "session", {"conv": conv(513, 1), "live": False})
        self.assertEqual([r["request"]["conv"] for r in self.deliveries(513)], [conv(513, 1), conv(513, 2)])
        self.assertEqual(self.state(513)["owner"], conv(513, 2))

    def test_the_backoff_resets_on_an_ack(self):
        self.subscribe(506, 1)
        s = self.observe(506)
        self.put(506, lambda st: st["wakes"][s["wake_key"]].update(backoff={conv(506, 1): {"n": 3, "until": 2e9}}))
        self.assertTrue(self.ack(506, 1)["acked"])
        self.assertEqual(self.wake(506, s["wake_key"])["backoff"], {})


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
        wait_until(lambda: ingress.missed(self.state(511)))
        self.assertEqual([r["request"]["conv"] for r in self.deliveries(511)], [conv(511, 1), conv(511, 2)])
        self.assertEqual(self.statuses(511), [("1", "offline", "deliver failed"), ("2", "offline", "no ack")])
        self.assertEqual((ingress.missed(self.state(511)), len(self.popups(511))), (s["wake_key"], 1))

    def test_a_retry_timer_skips_the_unread_target_still_backed_off_for_the_next(self):
        self.subscribe(516, 1, 2, 3)
        self.observe(516)
        self.unread(516, 2)
        self.settled(516, 1)
        wait_until(lambda: [r["request"]["conv"] for r in self.deliveries(516)][-1:] == [conv(516, 3)])
        self.wait_undelayed(516)
        self.assertEqual([r["request"]["conv"] for r in self.deliveries(516)], [conv(516, k) for k in (1, 2, 3)])
        self.assertEqual(self.state(516)["owner"], conv(516, 3))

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
        st, w = self.state(105), self.wake(105)
        self.assertEqual(self.statuses(105), [("1", "offline", "no ack"), ("2", "active", None)])
        self.assertEqual((st["owner"], ingress.current(st), w["phase"], w["to"]),
                         (conv(105, 2), s["wake_key"], "held", conv(105, 2)))
        self.observe(105, "c2")
        self.assertEqual(len(self.sends(105)), 2)

    def test_a_who_failure_during_failover_retries_instead_of_losing_the_wake(self):
        self.subscribe(122, 1, 2)
        self.observe(122)
        self.flag("who-down")
        self.settled(122, 1)
        w = self.wake(122)
        self.assertEqual((len(self.sends(122)), w["to"], w["phase"]), (1, conv(122, 2), "retry"))
        self.assertEqual(self.statuses(122), [("1", "offline", "no ack"), ("2", "active", None)])
        self.flag("who-down", False)
        wait_until(lambda: self.state(122).get("owner") == conv(122, 2))
        self.assertEqual(len(self.sends(122)), 2)

    def test_the_owner_pushing_acks_and_another_subscriber_does_not(self):
        self.subscribe(108, 1, 2)
        self.observe(108)
        self.call(108, "subscribe", {"sub": sub(108, 2, push={"sha": "c1", "at": int(time.time())})})
        self.assertEqual(self.wake(108)["phase"], "held")
        self.call(108, "subscribe", {"sub": sub(108, 1, push={"sha": "c2", "at": int(time.time())})})
        self.assertEqual(self.wake(108)["phase"], "answered")
        self.settled(108, 1)
        self.assertEqual(len(self.sends(108)), 1)
        self.assertEqual(self.statuses(108), [("1", "active", None), ("2", "active", None)])

    def test_a_declined_owner_stays_declined_when_its_timeout_fires(self):
        self.subscribe(120, 1, 2)
        self.observe(120)
        self.h.wait_completed(self.h.send("PR", URL.format(120), "decline", {"conv": conv(120, 1)}))
        self.wait_undelayed(120)
        self.assertEqual((self.state(120)["owner"], self.wake(120)["to"]), (conv(120, 2), conv(120, 2)),
                         "the decline hands the wake on at once")
        self.settled(120, 2)
        self.assertEqual([e.split()[1] for e in self.woken(120)], ["a120/s1", "a120/s2"])
        self.assertEqual(self.statuses(120), [("1", "declined", None), ("2", "offline", "no ack")])

    def test_nobody_left_sets_missed_and_pops_up_once_per_head(self):
        self.subscribe(109, 1, push={"sha": "aaaaaaa1", "at": 5})
        s = self.observe(109)
        self.settled(109, 1)
        wait_until(lambda: ingress.missed(self.state(109)))
        st, w = self.state(109), self.wake(109)
        self.assertEqual(self.statuses(109), [("1", "offline", "no ack")])
        self.assertEqual((ingress.missed(st), st["notified"], "owner" in st, "to" in w),
                         (s["wake_key"], {"aaaaaaa1": True}, False, False))
        self.assertTrue(w["packet"].startswith("WAKE ci-failed"))
        self.assertNotIn("You own this wake", w["packet"])
        pops = [e for e in self.sends(109) if e.startswith("send --notify me ")]
        self.assertEqual(len(pops), 1)
        self.assertIn("cd /w/109/1 && claude --resume c109-1", pops[0])
        self.observe(109, "c2", sha="aaaaaaa1", flags=("ci-failed", "conflict"))
        self.settled(109, 2)
        wait_until(lambda: ingress.missed(self.state(109)) not in (None, s["wake_key"]))
        self.assertEqual(len([e for e in self.sends(109) if e.startswith("send --notify")]), 1)
        self.assertEqual(len([e for e in self.sends(109) if e.startswith("send a109")]), 2, "a new key reaches it")
        self.observe(109, "c3", sha="ccccccc3")
        self.settled(109, 3)
        wait_until(lambda: len([e for e in self.sends(109) if e.startswith("send --notify")]) == 2)
        self.assertEqual(set(self.state(109)["notified"]), {"aaaaaaa1", "ccccccc3"})

    def test_a_pr_that_turns_healthy_before_the_timeout_does_not_fail_over(self):
        self.subscribe(125, 1, 2)
        s = self.observe(125)
        self.observe(125, "c2", flags=())
        self.assertEqual(self.wake(125, s["wake_key"])["phase"], "stale")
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
                    self.assertEqual(self.wake(n)["phase"], "answered")
                    [row] = st["acks"]
                    self.assertRegex(row.pop("at"), r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
                    self.assertEqual(row, {"key": s["wake_key"], "conv": conv(n, 1), "reason": why, "ask": False,
                                           "popped": None})
                self.settled(n, 1)
                st = self.state(n)
                if acked:
                    self.assertEqual((self.statuses(n), st["owner"], self.popups(n)),
                                     ([("1", "active", None)], conv(n, 1), []))
                    self.assertEqual({k: self.wake(n)["answered"][k] for k in ("by", "how")},
                                     {"by": conv(n, 1), "how": "ack"})
                else:
                    self.assertEqual((self.statuses(n), "owner" in st), ([("1", "offline", "no ack")], False))
                    [pop] = self.popups(n)
                    self.assertIn("no subscriber can take it", pop)
        self.observe(141, "c2")
        self.assertEqual(len(self.sends(141)), 1, "the acked state does not wake it again")
        self.observe(141, "c3", sha="bbbbbbb2")
        self.assertEqual([e.split()[1] for e in self.sends(141)], ["a141/s1", "a141/s1"], "a new state does")

    def test_a_late_ack_after_no_ack_counts_and_the_next_wake_reaches_its_session(self):
        why = "it took a while, but nothing to push"
        s = self.missed(170, 1)
        self.assertEqual(self.statuses(170), [("1", "offline", "no ack")])
        [pop] = self.popups(170)
        self.assertIn("no subscriber can take it", pop)
        self.assertEqual(self.ack(170, 1, why), {"acked": True, "key": s["wake_key"], "popped": None})
        st = self.state(170)
        self.assertEqual((self.statuses(170), st.get("owner"), self.wake(170)["phase"]),
                         ([("1", "active", None)], conv(170, 1), "answered"))
        [row] = st["acks"]
        row.pop("at")
        self.assertEqual(row, {"key": s["wake_key"], "conv": conv(170, 1), "reason": why, "ask": False, "popped": None,
                               "late": True})
        self.observe(170, "c2")
        self.assertEqual((len(self.woken(170)), len(self.popups(170))), (1, 1), "the late ack re-offers nothing")
        new = self.observe(170, "c3", sha="bbbbbbb2")
        wait_until(lambda: len(self.woken(170)) == 2)
        self.assertIn(conv(170, 1), self.wake(170, new["wake_key"])["read"])

    def test_a_no_ack_subscriber_is_offered_the_next_wake_key(self):
        self.missed(175, 1)
        self.assertEqual(self.statuses(175), [("1", "offline", "no ack")])
        self.observe(175, "c2")
        self.assertEqual(len(self.woken(175)), 1, "the wake it did not ack is not offered again")
        new = self.observe(175, "c3", sha="bbbbbbb2")
        wait_until(lambda: len(self.woken(175)) == 2)
        self.assertTrue(self.woken(175)[1].startswith("send a175/s1 WAKE ci-failed · PR #175 @ bbbbbbb"))
        self.assertIn(conv(175, 1), self.wake(175, new["wake_key"])["read"])

    def test_a_missed_wake_goes_to_a_subscriber_back_from_its_backoff_though_another_read_it(self):
        self.subscribe(184, 1, 2)
        self.flag("fail-a184_s2")
        self.missed(184, 1)
        self.flag("fail-a184_s2", False)
        self.backoff_due(184)
        self.observe(184, "c2")
        self.assertEqual([(r["request"]["conv"], r["reply"]["result"]) for r in self.deliveries(184)],
                         [(conv(184, 1), "delivered"), (conv(184, 2), "failed"), (conv(184, 2), "delivered")])
        self.assertEqual(len(self.popups(184)), 1, "the human hears of the head once")

    def test_a_push_of_another_head_by_the_session_the_missed_wake_went_to_answers_it(self):
        s = self.missed(176, 1)
        self.push(176, 1, "bbbbbbb2")
        st, w = self.state(176), self.wake(176, s["wake_key"])
        self.assertEqual((len(self.woken(176)), w["phase"], st.get("owner"), self.statuses(176)),
                         (1, "answered", conv(176, 1), [("1", "active", None)]),
                         "the missed wake is not offered again, and its session owns the PR")
        self.assertEqual({k: w["answered"][k] for k in ("by", "how", "sha")},
                         {"by": conv(176, 1), "how": "push", "sha": "bbbbbbb2"})
        new = self.observe(176, "c2", sha="bbbbbbb2")
        wait_until(lambda: len(self.woken(176)) == 2)
        self.assertTrue(self.woken(176)[1].startswith("send a176/s1 WAKE ci-failed · PR #176 @ bbbbbbb"))
        self.assertIn(conv(176, 1), self.wake(176, new["wake_key"])["read"])

    def test_a_push_answers_the_missed_wake_and_the_offer_of_another_key_still_on_its_way(self):
        self.missed(177, 1)
        self.flag("slow-a177_s1")
        url, threaded = URL.format(177), pr_state(177, flags=("ci-failed", "review-threads"), threads=[THREAD])
        self.h.wait_completed(self.h.send("PR", url, "observe", {"s": threaded, "cycle": "c2"}, f"observe:{url}:c2"))
        wait_until(lambda: len(self.woken(177)) == 2)
        self.h.call("PR", url, "subscribe", {"sub": sub(177, 1, push={"sha": "bbbbbbb2", "at": int(time.time())}),
                                             "take": False, "branch": True})
        st = self.state(177)
        self.assertEqual(([r["phase"] for r in st["wakes"].values()], st.get("owner")),
                         (["answered", "answered"], conv(177, 1)))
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
        self.assertEqual(([e.split(" · ")[0] for e in self.woken(183)], self.wake(183)["phase"], st.get("owner")),
                         (["send a183/s1 WAKE ci-failed", "send a183/s2 WAKE ci-failed"], "answered", conv(183, 1)),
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
        self.assertIsNone(ingress.missed(self.state(174)))
        for n, k in ((172, 2), (172, 9), (173, 1), (174, 1)):
            with self.subTest(n=n, k=k):
                before = self.state(n)
                self.assertEqual(self.ack(n, k), {"acked": False})
                self.assertEqual(self.state(n), before)


@unittest.skipIf(durable_harness.skip_reason(), durable_harness.skip_reason())
class AnsweredTests(Wakes, unittest.TestCase):
    """A push of another head by a session a wake was sent to, after it was sent, answers that wake; an answered wake
    is never offered again."""
    ACK_S = "1"

    def test_an_unread_wake_its_session_pushed_past_is_not_offered_again(self):
        # corgea/fusion#836: the host reported unread a wake its session read and pushed for.
        self.subscribe(601, 1)
        reply = self.unread(601, 1)
        self.observe(601)
        reply.unlink()
        self.push(601, 1, "bbbbbbb2")
        self.observe(601, "c2")
        self.assertEqual([r["reply"]["result"] for r in self.deliveries(601)], ["unknown"])

    def test_a_push_that_answers_a_missed_wake_makes_the_pusher_the_owner(self):
        self.subscribe(602, 2, 1)
        self.live(602, 2, live=False)
        self.observe(602)
        self.settled(602, 1)
        self.assertEqual(self.statuses(602), [("2", "offline", "deliver failed"), ("1", "offline", "no ack")])
        self.push(602, 1, "bbbbbbb2")
        self.assertEqual(self.state(602).get("owner"), conv(602, 1))
        self.live(602, 2)
        self.observe(602, "c2", sha="bbbbbbb2")
        self.assertEqual(self.deliveries(602)[-1]["request"]["conv"], conv(602, 1), "the next wake goes to its owner")

    def test_a_push_answering_an_older_wake_leaves_the_pr_to_the_session_holding_the_current_one(self):
        self.subscribe(604, 1, 2)
        self.observe(604)
        self.observe(604, "c2", flags=())
        self.call(604, "subscribe", {"sub": sub(604, 2), "take": True})
        s = self.observe(604, "c3", sha="bbbbbbb2")
        self.push(604, 1, "ccccccc3")
        st = self.state(604)
        self.assertEqual(self.wake(604, pr_state(604)["wake_key"])["phase"], "answered")
        self.assertEqual((st["owner"], self.wake(604, s["wake_key"])["phase"]), (conv(604, 2), "held"))
        self.assertTrue(ingress.held(st, conv(604, 2)), "its stop gate and resume still find the wake")

    def test_a_push_from_before_a_wake_was_offered_does_not_answer_it(self):
        self.missed(603, 1)
        self.push(603, 1, "bbbbbbb2", at=int(time.time()) - 600)
        wait_until(lambda: len(self.woken(603)) == 2)
        self.assertEqual([e.split(" · ")[0] for e in self.woken(603)], ["send a603/s1 WAKE ci-failed"] * 2)

    def test_an_offer_queued_before_its_wake_was_answered_is_not_delivered(self):
        s = self.missed(606, 1)
        self.push(606, 1, "bbbbbbb2")
        sent = len(self.deliveries(606))
        self.h.call("Owner", conv(606, 1), "offer", {
            "pr": URL.format(606), "key": s["wake_key"], "gen": "inv_queued", "packet": "WAKE ci-failed · PR #606",
            "next": "none", "s": None, "person": "me", "pane": "block:606-1", "cwd": "/w/606/1"})
        self.wait_undelayed(606)
        self.assertEqual(len(self.deliveries(606)), sent)

    def test_a_take_from_a_session_already_active_gets_the_missed_wake(self):
        self.missed(607, 1)
        reply = self.unread(607, 1)
        self.call(607, "subscribe", {"sub": sub(607, 1)})
        reply.unlink()
        self.call(607, "subscribe", {"sub": sub(607, 1), "take": True})
        self.assertEqual([r["reply"]["result"] for r in self.deliveries(607)], ["delivered", "unknown", "delivered"])

    def seed(self, n, state):
        ingress.request(ingress.admin_url() + "/services/PR/state", {"object_key": URL.format(n), "new_state": {
            k: list(json.dumps(v).encode()) for k, v in state.items()}}, method="POST", timeout=10)
        wait_until(lambda: self.state(n) == state)

    def test_an_earlier_builds_missed_wake_is_answered_by_its_sessions_push_or_late_ack(self):
        for n, answer in ((608, "push"), (609, "ack")):
            with self.subTest(answer=answer):
                s = pr_state(n)
                packet = {"key": s["wake_key"], "packet": f"WAKE ci-failed · PR #{n}"}
                gone = dict(sub(n, 1), owner=conv(n, 1), status="offline", since="2026-11-01T00:00:00Z", push=None,
                            offline={"why": "no ack", "at": "2026-11-01T00:15:00Z"})
                self.seed(n, {"subscribers": [gone], "last": dict(s, read_at="2026-11-01T00:00:00Z"),
                              "missed": packet, "wake": packet, "delivered": {s["wake_key"]: conv(n, 1)},
                              "notified": {s["sha"]: True}})
                self.observe(n)  # builds its record: its send time unknown, a push from then on answers it
                time.sleep(1)
                if answer == "push":
                    self.push(n, 1, "bbbbbbb2")
                else:
                    self.assertEqual(self.ack(n, 1), {"acked": True, "key": s["wake_key"], "popped": None})
                self.assertEqual((self.woken(n), self.state(n).get("owner")), ([], conv(n, 1)))


@unittest.skipIf(durable_harness.skip_reason(), durable_harness.skip_reason())
class FlipTests(Wakes, unittest.TestCase):
    """A read that moves past a wake (another key, or no flags) and back again: the wake is neither offered from a
    timer it outlived, nor lost, nor held past its holder's ack delay."""
    ACK_S = "3"

    def test_a_wake_a_read_moved_past_is_not_handed_on_by_its_timer(self):
        self.subscribe(611, 1, 2)
        self.observe(611)
        self.assertTrue(self.ack(611, 1)["acked"])
        self.observe(611, "c2", flags=("ci-failed", "review-threads"), threads=[THREAD])
        self.observe(611, "c3")
        self.settled(611, 2)
        self.assertEqual([e.split(" · ")[0] for e in self.woken(611)],
                         ["send a611/s1 WAKE ci-failed", "send a611/s1 WAKE ci-failed+review-threads"])
        self.assertEqual(self.statuses(611), [("1", "active", None), ("2", "active", None)])

    def test_a_missed_conflict_still_wakes_after_a_read_that_could_not_tell_mergeable(self):
        self.subscribe(612, 1)
        self.observe(612, flags=("conflict",))
        self.settled(612, 1)
        self.observe(612, "c2", flags=())  # mergeable UNKNOWN for one read after the base moved
        self.observe(612, "c3", flags=("conflict",))
        got = self.call(612, "session", {"conv": conv(612, 1), "live": True, "person": "me", "pane": "block:612-1",
                                         "cwd": "/w/612/1"})
        self.assertTrue((got["packet"] or "").startswith("WAKE conflict"), got)

    def test_a_wake_read_after_a_read_moved_past_it_fails_over_once_its_ack_delay_is_up(self):
        url, s = URL.format(613), pr_state(613)
        self.subscribe(613, 1, 2)
        self.flag("slow-a613_s1")
        self.h.send("PR", url, "observe", {"s": s, "cycle": "c1"}, f"observe:{url}:c1")
        wait_until(lambda: self.sends(613))
        self.observe(613, "c2", flags=())
        self.wait_undelayed(613)
        self.flag("slow-a613_s1", False)
        time.sleep(int(self.ACK_S) + 1)
        self.observe(613, "c3")
        self.assertEqual([e.split()[1] for e in self.woken(613)], ["a613/s1", "a613/s2"])
        self.assertEqual(self.statuses(613), [("1", "offline", "no ack"), ("2", "active", None)])

    def test_a_wake_that_keeps_coming_back_still_fails_over_at_its_ack_delay(self):
        # A CI re-run: red, then running (no flags), then red again, faster than the ack delay.
        self.subscribe(614, 1, 2)
        self.observe(614)
        deadline, c = time.monotonic() + int(self.ACK_S) + 2, 1
        while time.monotonic() < deadline:
            self.observe(614, f"c{c + 1}", flags=())
            self.observe(614, f"c{c + 2}")
            c += 2
        wait_until(lambda: any(e.startswith("send a614/s2 ") for e in self.woken(614)))
        self.assertEqual(self.statuses(614)[0], ("1", "offline", "no ack"))

    def test_a_session_back_while_its_missed_wake_was_not_current_gets_it_when_it_comes_back(self):
        self.subscribe(616, 1)
        self.observe(616)
        self.session(616, 1, False)
        self.observe(616, "c2", flags=())
        time.sleep(int(self.ACK_S) + 1)
        self.session(616, 1, True)
        self.observe(616, "c3")
        wait_until(lambda: len(self.deliveries(616)) == 2)
        self.assertEqual([r["request"]["conv"] for r in self.deliveries(616)], [conv(616, 1)] * 2)
        self.assertEqual(self.wake(616)["phase"], "held")

    def test_a_session_back_live_while_its_wake_was_away_gets_it_afresh_when_it_comes_back(self):
        self.subscribe(617, 1)
        self.observe(617)
        self.observe(617, "c2", flags=())
        self.session(617, 1, True)
        time.sleep(int(self.ACK_S) + 1)
        self.observe(617, "c3")
        self.assertEqual([r["request"]["conv"] for r in self.deliveries(617)], [conv(617, 1)] * 2)
        self.assertEqual((self.statuses(617), self.wake(617)["phase"]), ([("1", "active", None)], "held"))

    def test_a_take_of_a_missed_wake_its_session_read_starts_a_new_ack_delay(self):
        self.missed(618, 1)
        self.call(618, "subscribe", {"sub": sub(618, 1), "take": True})
        self.assertEqual((self.statuses(618), self.wake(618)["phase"], self.state(618).get("owner")),
                         ([("1", "active", None)], "held", conv(618, 1)))

    def test_the_session_a_wake_reached_acks_it_while_its_failover_waits_on_another(self):
        self.subscribe(615, 1, 2)
        s = self.observe(615)
        self.unread(615, 2)
        self.settled(615, 1)
        self.assertEqual(self.ack(615, 1), {"acked": True, "key": s["wake_key"], "popped": None})
        self.assertEqual(self.state(615)["owner"], conv(615, 1))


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
        self.assertEqual(self.wake(151)["phase"], "missed", "decline hands the wake on, here to nobody")
        self.assertEqual(self.ack(151, 1), {"acked": False})
        self.assertEqual(self.state(151), before)

    def test_a_wake_offered_but_not_yet_read_is_not_acked_and_an_earlier_builds_delivered_one_is(self):
        self.subscribe(152, 1)
        s = self.observe(152)
        self.put(152, lambda st: st["wakes"][s["wake_key"]].update(phase="offered", read={}))
        before = self.state(152)
        self.assertEqual(self.ack(152, 1), {"acked": False})
        self.assertEqual(self.state(152), before)
        w = self.wake(152)
        pending = {"key": s["wake_key"], "to": conv(152, 1), "at": w["at"], "gen": w["gen"]}
        self.put(152, lambda st: [st.pop("wakes"), st.update(pending=pending,
                                                             wake={"key": s["wake_key"], "packet": w["packet"]})])
        self.assertEqual(self.ack(152, 1), {"acked": True, "key": s["wake_key"], "popped": None},
                         "an earlier build's pending with no phase was delivered")
        self.assertEqual([k for k in ("pending", "wake") if k in self.state(152)], [])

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
        self.assertEqual((self.wake(155)["phase"], st["acks"][0]["popped"]), ("answered", False),
                         "the ack holds without its pop-up")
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

    def test_an_ending_owner_hands_its_pending_wake_to_the_next_subscriber_at_once(self):
        self.subscribe(201, 1, 2)
        s = self.observe(201)
        armed = self.armed(201)
        self.assertEqual(self.session(201, 1, False), {"changed": True, "packet": None})
        self.assertEqual([e.split()[1] for e in self.sends(201)], ["a201/s1", "a201/s2"])
        self.assertEqual(self.statuses(201), [("1", "offline", "session ended"), ("2", "active", None)])
        st, w = self.state(201), self.wake(201, s["wake_key"])
        self.assertEqual((st["owner"], w["to"], w["phase"]), (conv(201, 2), conv(201, 2), "held"))
        self.h.wait_completed(self.h.send("PR", URL.format(201), "timeout", armed))
        self.wait_undelayed(201)
        self.assertEqual(self.state(201), st)
        self.assertEqual(self.session(201, 1, False), {"changed": False, "packet": None})
        self.assertEqual((self.state(201), len(self.sends(201))), (st, 2))

    def test_a_wake_its_holder_exited_with_stays_missed_at_the_next_read(self):
        self.subscribe(219, 1)
        s = self.observe(219)
        self.session(219, 1, False)
        self.observe(219, "c2")
        self.assertEqual((len(self.deliveries(219)), len(self.popups(219)), ingress.missed(self.state(219))),
                         (1, 1, s["wake_key"]), "the session left: its resume or watch takes the wake back")

    def test_an_ending_subscriber_that_is_not_the_owner_leaves_the_owner_its_wake(self):
        self.subscribe(202, 1, 2)
        self.observe(202)
        before = self.wake(202)
        self.assertEqual(self.session(202, 2, False), {"changed": True, "packet": None})
        self.assertEqual(self.statuses(202), [("1", "active", None), ("2", "offline", "session ended")])
        self.assertEqual((self.state(202)["owner"], self.wake(202), len(self.sends(202))), (conv(202, 1), before, 1))

    def test_an_ending_owner_with_no_wake_pending_gives_up_the_pr(self):
        self.subscribe(208, 1, 2)
        self.observe(208)
        self.call(208, "subscribe", {"sub": sub(208, 1, push={"sha": "c1", "at": int(time.time())})})
        self.assertEqual(self.session(208, 1, False), {"changed": True, "packet": None})
        self.assertEqual(("owner" in self.state(208), self.wake(208)["phase"], len(self.sends(208))),
                         (False, "answered", 1))

    def test_a_wake_back_after_a_read_with_no_flags_goes_again_to_the_session_that_read_it(self):
        self.subscribe(240, 1)
        self.observe(240)
        self.live(240, 1, live=False)
        self.flag("resume-c240-1")
        self.observe(240, "c2", flags=())
        self.observe(240, "c3")
        self.assertEqual([(r["request"]["conv"], r["reply"]["result"]) for r in self.deliveries(240)],
                         [(conv(240, 1), "delivered"), (conv(240, 1), "resumed")])

    def test_a_decline_hands_the_wake_its_session_holds_to_the_next_at_once(self):
        self.subscribe(218, 1, 2)
        s = self.observe(218)
        self.assertEqual(self.call(218, "decline", {"conv": conv(218, 1)}), {"changed": True})
        w = self.wake(218, s["wake_key"])
        self.assertEqual((self.state(218).get("owner"), w["to"], w["phase"], w.get("tried")),
                         (conv(218, 2), conv(218, 2), "held", [conv(218, 1)]))
        self.assertEqual([r["request"]["conv"] for r in self.deliveries(218)], [conv(218, 1), conv(218, 2)])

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
        self.assertEqual(ingress.missed(self.state(230)), s["wake_key"])
        first, second = hook_twice(self.h, "SessionStart", 230, 1, source="resume", cwd="/w/230/1")
        self.assertEqual(first, "")
        self.assertTrue(second.startswith(f"cos: a WAKE for {URL.format(230)} came while this session was closed:\nWAKE"),
                        second)

    def test_a_resumed_session_takes_the_wake_it_missed_without_a_reason_send(self):
        self.subscribe(203, 1)
        s = self.observe(203)
        armed = self.armed(203)
        self.session(203, 1, False)
        self.assertEqual(ingress.missed(self.state(203)), s["wake_key"])
        sent = self.sends(203)
        got = self.session(203, 1, True)
        self.assertEqual(self.sends(203), sent)
        self.assertTrue(got["changed"])
        lines = got["packet"].split("\n")
        self.assertTrue(lines[0].startswith("WAKE ci-failed · PR #203 @ aaaaaaa"), lines[0])
        self.assertEqual(lines[-3:], footer(203, "none"))
        st, w = self.state(203), self.wake(203)
        self.assertEqual(self.statuses(203), [("1", "active", None)])
        self.assertEqual((st["owner"], w["phase"], w["to"]), (conv(203, 1), "held", conv(203, 1)))
        self.assertEqual(self.owner(203, 1)["wake"]["key"], s["wake_key"], "its Owner records the printed wake")
        # the delayed send reaches sys_invocation a few ms after PR.session returns
        wait_until(lambda: len(self.timeouts(203)) >= 2)
        self.assertEqual(len(self.timeouts(203)), 2, "the resumed assignment arms its own timer")
        self.assertEqual(self.session(203, 1, True), {"changed": False, "packet": None})
        self.h.wait_completed(self.h.send("PR", URL.format(203), "timeout", armed))
        self.wait_undelayed(203)
        self.assertEqual(self.state(203), st)
        self.h.wait_completed(self.h.send("PR", URL.format(203), "timeout", self.armed(203)))
        self.wait_undelayed(203)
        self.assertEqual(self.statuses(203), [("1", "offline", "no ack")])
        self.assertEqual(ingress.missed(self.state(203)), s["wake_key"])

    def test_a_session_that_died_holding_a_wake_unacked_gets_it_again_when_resumed(self):
        self.subscribe(231, 1)
        s = self.observe(231)
        armed = self.armed(231)
        self.assertEqual((armed["to"], self.wake(231)["phase"]), (conv(231, 1), "held"))
        # Killed before it acked (a reboot sends no SessionEnd that lands): the PR still sees it holding the wake.
        resume = {"conv": conv(231, 1), "live": True, "person": "me", "pane": "block:new", "cwd": "/w/231/1"}
        got = self.call(231, "session", resume)
        lines = got["packet"].split("\n")
        self.assertTrue(lines[0].startswith("WAKE ci-failed · PR #231 @ aaaaaaa"), lines[0])
        self.assertEqual(lines[-3:], footer(231, "none"))
        self.assertEqual(len(self.sends(231)), 1, "the hook prints it: no Reason send")
        st, w = self.state(231), self.wake(231)
        self.assertEqual((st["owner"], w["to"], w["phase"]), (conv(231, 1), conv(231, 1), "held"))
        self.assertNotEqual(w["gen"], armed["gen"])
        wait_until(lambda: len(self.timeouts(231)) >= 2)
        self.assertEqual(len(self.timeouts(231)), 2, "the new delivery arms its own timer")
        # The same start's second hook (a chief's own settings carry it beside its --settings) prints nothing more.
        self.assertEqual(self.call(231, "session", resume), {"changed": False, "packet": None})
        self.h.wait_completed(self.h.send("PR", URL.format(231), "timeout", armed))
        self.wait_undelayed(231)
        self.assertEqual(self.state(231), st, "the first delivery's timer does nothing")
        self.assertEqual(self.call(231, "ack", {"conv": conv(231, 1), "reason": "nothing to push", "ask": False}),
                         {"acked": True, "key": s["wake_key"], "popped": None})
        self.h.wait_completed(self.h.send("PR", URL.format(231), "timeout", dict(armed, gen=w["gen"])))
        self.wait_undelayed(231)
        st = self.state(231)
        self.assertEqual((st["owner"], self.wake(231)["phase"], self.statuses(231)),
                         (conv(231, 1), "answered", [("1", "active", None)]), "acked: its timer does nothing")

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
        self.assertEqual((self.wake(232)["to"], self.popups(232)), (conv(232, 1), []))
        # /exit is a clean exit: the wake goes on at once, here to nobody, so the human is popped up.
        self.subscribe(233, 1)
        s = self.observe(233)
        self.assertEqual(hook_twice(self.h, "SessionEnd", 233, 1, reason="prompt_input_exit"), ["", ""])
        wait_until(lambda: ingress.missed(self.state(233)))
        self.wait_undelayed(233)
        self.assertEqual((self.statuses(233), ingress.missed(self.state(233)), len(self.popups(233))),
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
        self.assertEqual((self.state(205)["owner"], self.wake(205)["phase"]), (conv(205, 2), "stale"),
                         "its unread offer left it for the next read")

    def test_a_declined_subscriber_ending_or_resuming_changes_nothing(self):
        self.subscribe(206, 1, 2)
        self.h.wait_completed(self.h.send("PR", URL.format(206), "decline", {"conv": conv(206, 2)}))
        self.wait_undelayed(206)
        self.live(206, 1, live=False)
        self.observe(206)
        before = self.state(206)
        self.assertTrue(ingress.missed(before))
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
        self.h.send("PR", url, "observe", {"s": s, "cycle": "c1"}, f"observe:{url}:c1")
        wait_until(lambda: self.sends(292))
        self.assertEqual(self.wake(292)["phase"], "offered")
        self.call(292, "subscribe", {"sub": sub(292, 2), "take": True})
        w = self.wake(292)
        self.assertEqual((self.state(292)["owner"], w["to"], w["phase"]), (conv(292, 2), conv(292, 2), "held"),
                         "the first offer's late delivered report changes nothing")
        self.assertEqual([e.split()[1] for e in self.sends(292)], ["a292/s1", "a292/s2"])

    def test_a_delivery_of_an_offer_another_session_took_since_lets_its_session_ack(self):
        self.subscribe(294, 1, 2)
        self.flag("slow-a294_s1")
        url, s = URL.format(294), pr_state(294)
        self.h.send("PR", url, "observe", {"s": s, "cycle": "c1"}, f"observe:{url}:c1")
        wait_until(lambda: self.sends(294))
        self.call(294, "subscribe", {"sub": sub(294, 2), "take": True})
        wait_until(lambda: conv(294, 1) in self.wake(294).get("read", {}))
        self.wait_undelayed(294)
        w = self.wake(294)
        self.assertEqual((self.state(294)["owner"], w["to"], w["phase"]), (conv(294, 2), conv(294, 2), "held"))
        self.assertEqual(self.ack(294, 1), {"acked": True, "key": s["wake_key"], "popped": None})

    def test_a_late_report_for_an_older_offer_changes_nothing(self):
        self.subscribe(210, 1, 2)
        s = self.observe(210)
        st = self.state(210)
        self.assertEqual((st["owner"], self.wake(210)["phase"]), (conv(210, 1), "held"))
        base = {"owner": conv(210, 1), "key": s["wake_key"], "gen": self.wake(210)["gen"], "why": "", "address": "x"}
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
        url, s = URL.format(214), pr_state(214, ready=True, rerequest=["alice"])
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
        self.observe(214, ready=True, rerequest=["alice"])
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
        self.assertEqual((st["owner"], self.wake(214)["phase"], [e.split()[1] for e in self.sends(214)]),
                         (conv(214, 2), "held", ["a214/s2"]))
        self.assertEqual([k for k in ingress.LEGACY if k in st], [], "the old fields went into wakes")

    def test_a_decline_builds_wakes_from_an_earlier_builds_fields_too(self):
        s = pr_state(217)
        old = [dict(sub(217, k), owner=conv(217, k), status="active", since="2026-11-01T00:00:00Z", push=None,
                    offline=None) for k in (1, 2)]
        self.put(217, lambda st: st.update(
            subscribers=old, last=dict(s, read_at="2026-11-01T00:00:00Z"), owner=conv(217, 1),
            pending={"key": s["wake_key"], "to": conv(217, 1), "at": "2026-11-01T00:00:00Z", "gen": "inv_old"},
            wake={"key": s["wake_key"], "packet": "WAKE ci-failed · PR #217"}))
        self.assertEqual(self.call(217, "decline", {"conv": conv(217, 2)}), {"changed": True})
        st = self.state(217)
        self.assertEqual([k for k in ingress.LEGACY if k in st], [], "the old fields went into wakes")
        self.assertEqual((self.wake(217)["phase"], self.wake(217)["to"], st["owner"]), ("held", conv(217, 1), conv(217, 1)))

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
        self.assertTrue(got.startswith("send a215/s1 WAKE ci-failed · PR #215 @ aaaaaaa"), got)
        st = self.state(215)
        self.assertEqual([(x["owner"], x["conv"], x["via"]) for x in st["subscribers"]],
                         [(conv(215, 1), conv(215, 1), "push")], "read as its conversation's, the binding dropped")
        self.assertEqual((st["owner"], self.wake(215)["to"], self.wake(215)["phase"]), (conv(215, 1), conv(215, 1), "held"))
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
                         {"conv": conv(401, 1), "pane": "block:401-1", "cwd": "/w/401/1", "resume": True,
                          "wake": {"pr": URL.format(401), "key": s["wake_key"], "ack_s": int(ACK_NEVER_FIRES_S)}})
        self.assertTrue(req["reply"].startswith("sign_"), req["reply"])
        self.assertTrue(req["packet"].startswith("WAKE ci-failed · PR #401"), req["packet"])
        self.assertIn("You own this wake. Next if you don't answer: a401/s2.", req["packet"])
        self.assertEqual(self.sends(401), [f"send a401/s1 {req['packet']}\n"])
        self.assertEqual((self.state(401)["owner"], self.wake(401)["phase"]), (conv(401, 1), "held"))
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
        self.assertEqual((self.state(402)["owner"], self.wake(402)["to"], self.wake(402)["phase"]),
                         (conv(402, 1),) * 2 + ("held",))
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
        for n, result in ((404, "unknown"), (405, "none"), (407, "other-id"), (408, "not-json")):
            with self.subTest(result=result):
                self.subscribe(n, 1, 2)
                self.reply(n, 1, result)
                self.observe(n)
                self.assertEqual(("owner" in self.state(n), self.wake(n)["phase"]), (False, "stale"))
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
        self.subscribe(410, 1, 2, 3)
        self.reply(410, 2, "unknown")
        self.reply(410, 3, "none")
        self.observe(410, state="CLOSED", flags=())
        self.assertEqual(list(self.state(410)["told"]), [conv(410, 1)])
        self.assertNotIn("ended", self.state(410))
        self.reply(410, 2, None)
        self.reply(410, 3, None)
        self.observe(410, "c2", state="CLOSED", flags=())
        got = [(r["request"]["conv"][-1], r["reply"]["result"]) for r in self.deliveries(410)]
        self.assertEqual((sorted(got[:3]), sorted(got[3:])),
                         ([("1", "delivered"), ("2", "unknown"), ("3", "none")], [("2", "delivered"), ("3", "delivered")]))
        self.assertEqual(sorted(self.state(410)["told"]), [conv(410, k) for k in (1, 2, 3)])
        self.assertIn("ended", self.state(410))

    def test_an_end_notice_to_a_gone_session_resumes_nothing_and_is_given_up(self):
        self.subscribe(411, 1)
        self.call(411, "subscribe", {"sub": sub(411, 2, address="", via="push")})
        self.flag("resume-c411-2")
        self.observe(411, state="MERGED", flags=())
        got = {r["request"]["conv"]: (r["request"]["resume"], r["reply"]["result"]) for r in self.deliveries(411)}
        self.assertEqual(got, {conv(411, 1): (False, "delivered"), conv(411, 2): (False, "failed")})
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

    def test_a_push_that_acks_the_wake_leaves_nothing_owed(self):
        self.subscribe(502, 1)
        self.observe(502)
        self.call(502, "subscribe", {"sub": sub(502, 1, push={"sha": "c1", "at": int(time.time())})})
        self.assertEqual(self.wake(502)["phase"], "answered")
        self.assertEqual(self.stop(502, 1), NOTHING)

    def test_a_pr_read_healthy_after_its_wake_leaves_nothing_owed(self):
        self.subscribe(503, 1)
        self.observe(503)
        self.observe(503, "c2", flags=())
        self.assertEqual(self.stop(503, 1), NOTHING)

    def test_a_wake_the_prs_read_moved_past_is_not_owed_and_the_unanswered_one_it_came_back_to_is(self):
        self.subscribe(511, 1)
        self.observe(511)
        past = self.observe(511, "c2", flags=("ci-failed", "conflict"))
        s = self.observe(511, "c3")
        self.assertEqual(self.wake(511, past["wake_key"])["phase"], "stale")
        self.assertEqual(self.stop(511, 1)["owed"], self.owed((511, s)))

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
        self.assertEqual(self.wake(504)["phase"], "missed", "decline hands the wake on, here to nobody")
        self.assertEqual(self.stop(504, 1), NOTHING)

    def test_a_wake_another_session_took_is_owed_by_that_session_alone(self):
        self.subscribe(505, 1, 2)
        s = self.observe(505)
        self.call(505, "subscribe", {"sub": sub(505, 2), "take": True})
        self.assertEqual(self.stop(505, 1), NOTHING)
        self.assertEqual(self.stop(505, 2)["owed"], self.owed((505, s)))

    def test_a_wake_still_offered_is_not_owed_and_an_earlier_builds_delivered_one_is(self):
        self.subscribe(506, 1)
        s = self.observe(506)
        self.put(506, lambda st: st["wakes"][s["wake_key"]].update(phase="offered"))
        self.assertEqual(self.stop(506, 1), NOTHING)
        w = self.wake(506)
        pending = {"key": s["wake_key"], "to": conv(506, 1), "at": w["at"], "gen": w["gen"]}
        self.put(506, lambda st: [st.pop("wakes"), st.update(pending=pending)])
        self.assertEqual(self.stop(506, 1)["owed"], self.owed((506, s)), "an earlier build's pending with no phase "
                                                                         "was delivered")

    def test_a_push_while_the_wake_was_offered_answers_it(self):
        self.subscribe(507, 1)
        s = self.observe(507)
        self.put(507, lambda st: st["wakes"][s["wake_key"]].update(phase="offered"))
        self.call(507, "subscribe", {"sub": sub(507, 1, push={"sha": "c1", "at": int(time.time()) + 1})})
        self.assertEqual(self.wake(507)["phase"], "answered")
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

    def test_a_wake_key_back_waits_to_settle_and_carries_the_failures_of_its_read(self):
        self.subscribe(207, 1)
        lint = {"rollup": "FAILURE", "failed": [{"name": "lint", "url": ""}], "pending": [], "pass": 0}
        self.observe(207, "c1", checks=lint)
        self.observe(207, "c2", checks=lint)
        self.observe(207, "c3", flags=(), checks={"rollup": "SUCCESS", "failed": [], "pending": [], "pass": 2})
        self.observe(207, "c4", checks={"rollup": "FAILURE", "failed": [UNIT], "pending": ["e2e"], "pass": 0})
        self.assertEqual(len(self.sends(207)), 1, "a check still runs")
        self.observe(207, "c5", checks={"rollup": "FAILURE", "failed": [UNIT, E2E], "pending": [], "pass": 0})
        got = self.sends(207)
        self.assertEqual(len(got), 2)
        self.assertIn("\nfailed: unit\n", got[1])
        self.assertNotIn("lint", got[1])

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
        self.assertEqual(self.wake(205)["to"], conv(205, 1))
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
        self.assertEqual(self.wake(301)["to"], conv(301, 1))
        at = int(time.time())
        self.push(301, 1, "p2", at)
        self.settled(301, 1)
        st = self.state(301)
        self.assertEqual(self.statuses(301), [("1", "active", None), ("2", "active", None)])
        self.assertEqual((self.wake(301)["phase"], st["owner"], st["subscribers"][0]["push"], len(self.sends(301))),
                         ("answered", conv(301, 1), {"sha": "p2", "at": at}, 1))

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

    def test_a_push_branch_promote_carries_answers_the_missed_wake_only_when_it_came_after_the_offer(self):
        for n, ago in ((307, 0), (308, 600)):
            with self.subTest(pushed_before_the_offer=bool(ago)):
                s = self.missed(n, 1)
                self.push(n, 1, "bbbbbbb2", int(time.time()) - ago, branch=f"promoted-{n}")
                self.promote(n, branch=f"promoted-{n}")
                if ago:
                    wait_until(lambda: len(self.woken(n)) >= 2)
                    self.wait_undelayed(n)
                    self.assertEqual(len(self.woken(n)), 2)
                else:
                    wait_until(lambda: self.wake(n, s["wake_key"]).get("phase") == "answered")
                    self.wait_undelayed(n)
                    self.assertEqual({k: self.wake(n, s["wake_key"])["answered"][k] for k in ("by", "how", "sha")},
                                     {"by": conv(n, 1), "how": "push", "sha": "bbbbbbb2"})
                    self.assertEqual(len(self.woken(n)), 1)

    def test_prune_clears_a_promoted_branch_a_week_after_its_last_push(self):
        self.push(304, 1, "r1", 100, branch="idle")
        self.promote(304, branch="idle")
        wait_until(lambda: self.state(304).get("subscribers"))
        self.h.wait_completed(self.h.send("Branch", "o/r idle", "prune"))
        self.assertEqual(self.h.state("Branch", "o/r idle"), {})
        self.push(304, 1, "r2", 200, branch="idle")
        self.assertEqual(self.state(304)["subscribers"][0]["push"], {"sha": "r1", "at": 100})


if __name__ == "__main__":
    unittest.main()
