import json
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import durable_harness
from durable_harness import wait_until

from cos.bin import prstate

URL = "https://github.com/o/r/pull/{}"


def conv(n, k):
    return f"claude-code:c{n}-{k}"


def sub(n, k, **more):
    return {"conv": conv(n, k), "address": f"a{n}/s{k}", "worktree": f"/w/{n}/{k}", "via": "watch", **more}


def pr_state(n, sha="aaaaaaa1", flags=("ci-failed",), state="OPEN"):
    s = {"state": state, "number": n, "title": "t", "url": URL.format(n), "branch": "feat", "base": "main",
         "base_sha": "b" * 40, "sha": sha, "flags": list(flags), "checks": {"failed": [{"name": "unit", "url": ""}]},
         "threads": [], "comments": []}
    s["wake_key"] = prstate.wake_key(s)
    return s


STUB = r"""
echo "$*" >>"{d}/reason-network.log"
case "$1" in
who)
  [ -e "{d}/who-down" ] && exit 1
  f="{d}/who-$CLAUDE_CODE_SESSION_ID.json"
  if [ -e "$f" ]; then cat "$f"; else echo '{{"person": "me", "sessions": []}}'; fi ;;
send)
  [ -e "{d}/fail-$(echo "$2" | tr / _)" ] && exit 1 ;;
esac
exit 0
"""


@unittest.skipIf(durable_harness.skip_reason(), durable_harness.skip_reason())
class PRWakeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.h = durable_harness.Harness({"COS_ACK_S": "1"})
        cls.h.stub("reason-network", STUB.format(d=cls.h.stubs))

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
            self.h.call("PR", URL.format(n), "subscribe", {"sub": sub(n, k, **more)})

    def observe(self, n, cycle="c1", tracked=False, **kw):
        s = pr_state(n, **kw)
        self.h.wait_completed(self.h.send("PR", URL.format(n), "observe", {"s": s, "cycle": cycle, "tracked": tracked},
                                          f"observe:{URL.format(n)}:{cycle}"))
        return s

    def sends(self, n):
        try:
            log = (self.h.stubs / "reason-network.log").read_text()
        except OSError:
            return []
        url = re.escape(URL.format(n)) + r"(?!\d)"
        return [e for e in re.split(r"^(?=(?:send|who) )", log, flags=re.M) if e.startswith("send ") and re.search(url, e)]

    def state(self, n):
        return self.h.state("PR", URL.format(n))

    def statuses(self, n):
        return [(s["conv"][-1], s["status"], (s["offline"] or {}).get("why")) for s in self.state(n)["subscribers"]]

    def timeouts(self, n):
        return self.h.invocations(f"PR/{URL.format(n)}/timeout")

    def settled(self, n, count):
        wait_until(lambda: len([r for r in self.timeouts(n) if r["status"] == "completed"]) >= count)

    def test_the_first_subscriber_gets_one_send_naming_the_fallback(self):
        self.subscribe(101, 1, 2)
        s = self.observe(101)
        got = self.sends(101)
        self.assertEqual(len(got), 1)
        lines = got[0].rstrip("\n").split("\n")
        self.assertTrue(lines[0].startswith("send a101/s1 WAKE ci-failed · PR #101 @ aaaaaaa"), lines[0])
        self.assertIn("You own this wake. Next if you don't answer: a101/s2.", lines)
        self.assertEqual(lines[-1], f"cos unwatch {URL.format(101)} stops these.")
        st = self.state(101)
        self.assertEqual((st["owner"], st["delivered"], st["pending"]["to"]),
                         (conv(101, 1), {s["wake_key"]: conv(101, 1)}, conv(101, 1)))
        self.assertEqual(st["pending"]["key"], s["wake_key"])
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
        self.assertEqual(self.statuses(103), [("1", "offline", "send failed"), ("2", "active", None)])
        self.assertEqual(self.state(103)["owner"], conv(103, 2))
        self.assertIn("Next if you don't answer: none.", self.sends(103)[1])

    def test_a_failed_who_read_changes_nothing(self):
        self.subscribe(104, 1, 2)
        self.flag("who-down")
        self.observe(104)
        st = self.state(104)
        self.assertEqual(self.sends(104), [])
        self.assertEqual([k for k in ("owner", "delivered", "pending", "missed", "notified") if k in st], [])
        self.assertEqual(self.statuses(104), [("1", "active", None), ("2", "active", None)])
        self.flag("who-down", False)
        self.observe(104, "c2")
        self.assertEqual(len(self.sends(104)), 1)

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

    def test_an_ack_before_the_timeout_stops_the_failover(self):
        self.subscribe(106, 1, 2)
        s = self.observe(106)
        self.h.wait_completed(self.h.send("PR", URL.format(106), "ack", {"conv": conv(106, 1), "key": s["wake_key"]}))
        self.assertNotIn("pending", self.state(106))
        self.settled(106, 1)
        self.assertEqual(len(self.sends(106)), 1)
        self.assertEqual(self.statuses(106), [("1", "active", None), ("2", "active", None)])
        self.assertEqual(self.state(106)["owner"], conv(106, 1))

    def test_an_ack_for_another_key_leaves_the_wake_pending(self):
        self.subscribe(107, 1)
        s = self.observe(107)
        self.h.wait_completed(self.h.send("PR", URL.format(107), "ack", {"conv": conv(107, 1), "key": "old"}))
        self.assertEqual(self.state(107)["pending"]["key"], s["wake_key"])

    def test_an_ack_from_another_conversation_leaves_the_wake_pending(self):
        self.subscribe(121, 1, 2)
        s = self.observe(121)
        self.h.wait_completed(self.h.send("PR", URL.format(121), "ack", {"conv": conv(121, 2), "key": s["wake_key"]}))
        self.assertEqual(self.state(121)["pending"]["to"], conv(121, 1))

    def test_a_who_failure_during_failover_retries_instead_of_losing_the_wake(self):
        self.subscribe(122, 1, 2)
        self.observe(122)
        self.flag("who-down")
        self.settled(122, 1)
        st = self.state(122)
        self.assertEqual((len(self.sends(122)), st["pending"]["to"]), (1, conv(122, 1)))
        self.assertEqual(self.statuses(122), [("1", "offline", "no ack"), ("2", "active", None)])
        self.flag("who-down", False)
        wait_until(lambda: self.state(122).get("owner") == conv(122, 2))
        self.assertEqual(len(self.sends(122)), 2)

    def test_a_stale_push_does_not_ack(self):
        self.subscribe(123, 1, push={"sha": "c9", "at": 9})
        self.observe(123)
        self.h.call("PR", URL.format(123), "subscribe", {"sub": sub(123, 1, push={"sha": "c1", "at": 1})})
        self.assertIn("pending", self.state(123))

    def test_a_malformed_wake_key_fails_terminally(self):
        s = pr_state(124)
        s["wake_key"] = "nope"
        with self.assertRaises(durable_harness.ingress.Error):
            self.h.call("PR", URL.format(124), "observe", {"s": s, "cycle": "c1", "tracked": False})

    def test_the_owner_pushing_acks_and_another_subscriber_does_not(self):
        self.subscribe(108, 1, 2)
        self.observe(108)
        self.h.call("PR", URL.format(108), "subscribe", {"sub": sub(108, 2, push={"sha": "c1", "at": 5})})
        self.assertIn("pending", self.state(108))
        self.h.call("PR", URL.format(108), "subscribe", {"sub": sub(108, 1, push={"sha": "c2", "at": 6})})
        self.assertNotIn("pending", self.state(108))
        self.settled(108, 1)
        self.assertEqual(len(self.sends(108)), 1)
        self.assertEqual(self.statuses(108), [("1", "active", None), ("2", "active", None)])

    def test_a_declined_owner_stays_declined_when_its_timeout_fires(self):
        self.subscribe(120, 1, 2)
        self.observe(120)
        self.h.wait_completed(self.h.send("PR", URL.format(120), "decline", {"conv": conv(120, 1)}))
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
        self.assertEqual(len([e for e in self.sends(109) if e.startswith("send --notify")]), 1)
        self.assertEqual(len([e for e in self.sends(109) if e.startswith("send a109")]), 1)
        self.assertNotEqual(self.state(109)["missed"]["key"], s["wake_key"])
        self.observe(109, "c3", sha="ccccccc3")
        self.assertEqual(len([e for e in self.sends(109) if e.startswith("send --notify")]), 2)
        self.assertEqual(set(self.state(109)["notified"]), {"aaaaaaa1", "ccccccc3"})

    def test_a_subscriber_with_no_live_session_is_offline_gone(self):
        self.subscribe(110, 1)
        self.live(110, 1, live=False)
        self.observe(110)
        self.assertEqual(self.statuses(110), [("1", "offline", "gone")])
        self.assertEqual([e.split()[1] for e in self.sends(110)], ["--notify"])
        self.assertIn("missed", self.state(110))

    def test_the_first_subscriber_back_gets_the_missed_packet(self):
        self.subscribe(111, 1, 2)
        self.live(111, 1, live=False)
        self.live(111, 2, live=False)
        s = self.observe(111)
        self.assertEqual(self.statuses(111), [("1", "offline", "gone"), ("2", "offline", "gone")])
        self.assertEqual(len(self.sends(111)), 1)
        pop = self.sends(111)[0]
        self.assertLess(pop.index("c111-1"), pop.index("c111-2"))
        self.live(111, 2)
        self.h.call("PR", URL.format(111), "subscribe", {"sub": sub(111, 2, push={"sha": "aaaaaaa1", "at": 9})})
        got = self.sends(111)
        self.assertEqual([e.split()[1] for e in got], ["--notify", "a111/s2"])
        self.assertIn("WAKE ci-failed", got[1])
        st = self.state(111)
        self.assertEqual((st["owner"], "missed" in st, st["delivered"][s["wake_key"]]), (conv(111, 2), False, conv(111, 2)))
        self.assertEqual(self.statuses(111), [("1", "offline", "gone"), ("2", "active", None)])

    def test_a_subscriber_seen_live_returns_without_taking_over(self):
        self.subscribe(112, 1, 2)
        self.live(112, 1, live=False)
        self.subscribe(112, 3)
        self.live(112, 2, live=False)
        self.observe(112)
        self.assertEqual(self.statuses(112), [("1", "offline", "gone"), ("2", "offline", "gone"), ("3", "active", None)])
        self.assertEqual(self.state(112)["owner"], conv(112, 3))
        self.live(112, 1)
        self.observe(112, "c2", sha="bbbbbbb2")
        self.assertEqual(self.statuses(112), [("1", "active", None), ("2", "offline", "gone"), ("3", "active", None)])
        self.assertEqual([e.split()[1] for e in self.sends(112)], ["a112/s3", "a112/s3"])
        self.assertEqual(self.state(112)["owner"], conv(112, 3))

    def test_an_ended_pr_tells_each_non_declined_subscriber_once(self):
        self.subscribe(113, 1, 2, 3)
        self.h.wait_completed(self.h.send("PR", URL.format(113), "decline", {"conv": conv(113, 2)}))
        wait_until(lambda: URL.format(113) in self.h.state("Poller", "o").get("keys", []))
        self.observe(113, state="MERGED", flags=())
        got = self.sends(113)
        self.assertEqual([e.split()[1] for e in got], ["a113/s1", "a113/s3"])
        want = f"o/r#113 {URL.format(113)} merged; nothing more comes for it. Carry on with what waited on it, if anything."
        self.assertEqual([e.split(" ", 2)[2].strip() for e in got], [f"cos-heartbeat: {want}"] * 2)
        st = self.state(113)
        self.assertEqual(sorted(st["told"]), [conv(113, 1), conv(113, 3)])
        self.assertIn("at", st["ended"])
        self.assertIn(URL.format(113), self.h.state("Poller", "o")["keys"])
        self.assertEqual([r["status"] for r in self.h.invocations(f"PR/{URL.format(113)}/prune")], ["scheduled"])
        self.observe(113, "c2", state="MERGED", flags=())
        self.assertEqual(len(self.sends(113)), 2)
        self.assertEqual([r["status"] for r in self.h.invocations(f"PR/{URL.format(113)}/prune")], ["scheduled"])

    def test_a_failed_end_notice_is_retried_for_that_subscriber_only(self):
        self.subscribe(114, 1, 2)
        self.flag("fail-a114_s2")
        self.observe(114, state="CLOSED", flags=())
        self.assertEqual(list(self.state(114)["told"]), [conv(114, 1)])
        self.assertNotIn("ended", self.state(114))
        self.flag("fail-a114_s2", False)
        self.observe(114, "c2", state="CLOSED", flags=())
        self.assertEqual([e.split()[1] for e in self.sends(114)], ["a114/s1", "a114/s2", "a114/s2"])
        self.assertIn("ended", self.state(114))

    def test_a_tracked_pr_is_left_to_the_ledger_task(self):
        self.subscribe(115, 1)
        self.observe(115, tracked=True)
        self.observe(115, "c2", tracked=True, state="MERGED", flags=())
        self.assertEqual(self.sends(115), [])
        self.assertEqual([k for k in ("owner", "delivered", "told", "ended") if k in self.state(115)], [])

    def test_a_pr_with_no_flags_sends_nothing(self):
        self.subscribe(116, 1)
        self.observe(116, flags=())
        self.assertEqual(self.sends(116), [])

    def test_prune_clears_an_ended_pr_at_its_own_end_and_its_poller_key_and_keeps_a_live_one(self):
        self.subscribe(117, 1)
        self.subscribe(118, 1)
        self.observe(117, state="MERGED", flags=())
        wait_until(lambda: {URL.format(117), URL.format(118)} <= set(self.h.state("Poller", "o").get("keys", [])))
        at = self.state(117)["ended"]["at"]
        self.h.wait_completed(self.h.send("PR", URL.format(117), "prune", {"at": "2026-01-01T00:00:00Z"}))
        self.assertEqual(self.state(117)["ended"], {"at": at})
        for n in (117, 118):
            self.h.wait_completed(self.h.send("PR", URL.format(n), "prune", {"at": at}))
        self.assertEqual(self.state(117), {})
        self.assertIn("subscribers", self.state(118))
        wait_until(lambda: URL.format(117) not in self.h.state("Poller", "o")["keys"])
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

    def test_a_pr_that_turns_healthy_before_the_timeout_does_not_fail_over(self):
        self.subscribe(125, 1, 2)
        self.observe(125)
        self.observe(125, "c2", flags=())
        self.assertNotIn("pending", self.state(125))
        self.settled(125, 1)
        self.assertEqual(len(self.sends(125)), 1)
        self.assertEqual(self.statuses(125), [("1", "active", None), ("2", "active", None)])

    def test_an_end_notice_with_no_address_waits_for_a_successful_read(self):
        self.subscribe(126, 1)
        self.live(126, 2)
        self.h.call("PR", URL.format(126), "subscribe", {"sub": sub(126, 2, address="")})
        self.flag("who-down")
        self.observe(126, state="MERGED", flags=())
        self.assertEqual(list(self.state(126)["told"]), [conv(126, 1)])
        self.assertNotIn("ended", self.state(126))
        self.flag("who-down", False)
        self.observe(126, "c2", state="MERGED", flags=())
        self.assertEqual([e.split()[1] for e in self.sends(126)], ["a126/s1", "a126/s2"])
        self.assertIn("ended", self.state(126))

    def test_an_end_notice_with_no_session_and_no_address_is_given_up(self):
        self.subscribe(127, 1)
        self.h.call("PR", URL.format(127), "subscribe", {"sub": sub(127, 2, address="")})
        self.observe(127, state="MERGED", flags=())
        self.assertEqual([e.split()[1] for e in self.sends(127)], ["a127/s1"])
        self.assertIn("ended", self.state(127))


if __name__ == "__main__":
    unittest.main()
