import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wake_harness import URL, Wakes, conv, sub  # noqa: E402

import prstate  # noqa: E402
import review_queue  # noqa: E402
import wakes  # noqa: E402

READY = {"flags": (), "review": "APPROVED"}
REJECTED = ("cos decide: the human rejected your PR {url} @ {sha}: split it\n"
            "Treat it as a review that requested changes: fix what it names, push once, then end your turn.")


class DecideTests(Wakes, unittest.TestCase):
    """A ready PR a session watches: the human's pop-up once per head, its cos queue item, and cos decide's record."""

    def queue(self, n):
        """(id, head) of each cos queue item for PR n, read from the docs as cos queue reads them."""
        return [(i["id"], i["sha"]) for i in review_queue.watch_items(wakes.read()) if i["pr"] == URL.format(n)]

    def decide(self, n, sha, verdict, reason=""):
        return wakes.decide(URL.format(n), sha, verdict, reason, fx=self.fx, now=self.t)

    def decisions(self, n):
        return [(d["sha"], d["verdict"], d["reason"], d["told"]) for d in self.state(n).get("decisions", [])]

    def test_a_cos_watch_pr_pops_up_once_per_head_and_is_decided_once_per_head(self):
        url, item, d1, d2 = URL.format(1), "watch:ready:o/r#1", "d" * 40, "e" * 40
        self.subscribe(1, 1)
        self.observe(1, sha=d1, **READY)
        popup = f"send --notify me cos o/r#1: t {url} is ready to merge (review APPROVED, checks green); cos queue lists it"
        self.assertEqual(self.popups(1), [popup])
        self.assertEqual(self.state(1)["ready"]["sha"], d1)
        self.observe(1, "c2", sha=d1, **READY)
        self.assertEqual(self.popups(1), [popup])
        self.assertEqual(self.queue(1), [(item, d1)])

        self.assertEqual(self.decide(1, d1, "reject", "split it"), {"recorded": True, "told": "a1/s1"})
        self.assertEqual([e for e in self.sends(1) if not e.startswith("send --notify")],
                         ["send a1/s1 " + REJECTED.format(url=url, sha=d1[:7])])
        self.assertEqual(self.decisions(1), [(d1, "reject", "split it", "a1/s1")])
        before = self.state(1)
        replay = self.decide(1, d1, "approve")
        self.assertEqual((replay["recorded"], replay["decided"]["verdict"]), (False, "reject"))
        self.assertEqual((self.state(1)["decisions"], len(self.sends(1))), (before["decisions"], 2))
        self.assertEqual(self.queue(1), [])

        self.observe(1, "c3", sha=d2, **READY)
        self.assertEqual(len(self.popups(1)), 2)
        self.assertEqual(self.queue(1), [(item, d2)])
        self.assertEqual(self.decide(1, d2, "approve"), {"recorded": True, "told": None})
        self.assertEqual(self.decisions(1)[1:], [(d2, "approve", "", None)])
        self.assertEqual(self.queue(1), [])

    def test_a_pushed_pr_pops_up_only_once_its_session_runs_cos_watch(self):
        self.live(3, 1)
        self.call_subscribe(3, sub(3, 1, via="push", push={"sha": "f1", "at": 1}))
        self.observe(3, sha="f1", **READY)
        self.observe(3, "c2", sha="f1", **READY)
        self.assertEqual(self.state(3)["ready"]["sha"], "f1")
        self.assertEqual((self.popups(3), self.queue(3)), ([], []))
        self.call_subscribe(3, sub(3, 1))
        self.assertEqual([s["via"] for s in self.state(3)["subscribers"]], ["watch"])
        self.observe(3, "c3", sha="f1", **READY)
        self.assertEqual(len(self.popups(3)), 1)
        self.assertEqual(self.queue(3), [("watch:ready:o/r#3", "f1")])

    def test_a_pr_with_no_checks_is_ready_after_the_grace_once_per_head(self):
        none = dict(READY, checks={"rollup": "NONE"})
        self.subscribe(4, 1)
        with mock.patch.object(prstate, "NO_CHECKS_S", 120):
            self.observe(4, sha="g1", **none)
            since = self.state(4)["no_checks"]
            self.assertEqual((since["sha"], "ready" in self.state(4)), ("g1", False))
            self.t += 120
            self.observe(4, "c2", sha="g1", **none)
            self.assertEqual(self.popups(4), [f"send --notify me cos o/r#4: t {URL.format(4)} is ready to merge (review "
                                              "APPROVED, no checks); cos queue lists it"])
            self.assertEqual(self.state(4)["no_checks"], since)
            self.assertEqual(self.queue(4), [("watch:ready:o/r#4", "g1")])
            self.observe(4, "c3", sha="g2", **none)
            st = self.state(4)
            self.assertEqual((st["no_checks"]["sha"], "ready" in st, st["last"]["sha"]), ("g2", False, "g2"))
            self.t += 120
            self.observe(4, "c4", sha="g2", **none)
            self.observe(4, "c5", sha="g2", **none)
        self.assertEqual(len(self.popups(4)), 2)

    def test_decide_validates_and_a_reject_reaching_nobody_still_records(self):
        url = URL.format(2)
        wakes.subscribe(url, {"conv": "claude-code:gone-2", "via": "watch"}, now=self.t)
        for sha, verdict, reason in (("", "approve", ""), ("e1", "maybe", ""), ("e1", "note", " "),
                                     ("e1", "reject", "")):
            with self.subTest(verdict=verdict, reason=reason), self.assertRaises(ValueError):
                self.decide(2, sha, verdict, reason)
        self.assertEqual(self.decisions(2), [])
        self.assertEqual(self.decide(2, "e1", "reject", "no"), {"recorded": True, "told": None})
        for reason in ("first", "second", "first"):
            self.decide(2, "e1", "note", reason)
        self.assertEqual(self.decisions(2), [("e1", "reject", "no", ""), ("e1", "note", "first", None),
                                             ("e1", "note", "second", None)])
        self.assertEqual(self.sends(2), [])
        wakes.subscribe(url, {"conv": "claude-code:gone-2b", "address": "me/g2b", "via": "watch"}, now=self.t)
        self.assertEqual(self.decide(2, "e1", "reject", "no"),
                         {"recorded": False, "decided": self.state(2)["decisions"][0]})
        self.assertEqual(self.decide(2, "e2", "reject", "queued"), {"recorded": True, "told": "me/g2b"})
        self.assertEqual([e.split(" ", 2)[1] for e in self.sends(2)], ["me/g2b"])

    def test_a_decide_whose_receipt_fails_after_its_reject_went_says_which_step_failed(self):
        self.subscribe(6, 1)
        item, locked = {"pr": URL.format(6), "sha": "k" * 40}, wakes.Error(f"{wakes.db_path()}: database is locked")
        with mock.patch.object(wakes, "Effects", return_value=self.fx), \
                mock.patch.object(wakes, "marked", side_effect=locked):
            got = review_queue.act_watch(item, "watch:ready:o/r#6", "reject", "split it")
        self.assertEqual(got, (1, f"recorded in {URL.format(6)}'s PR doc: reject watch:ready:o/r#6\ntold a6/s1\n"
                                  f"cos decide: who was told is not recorded ({locked}), so cos serve's loop sends the "
                                  "rejection again 10 minutes on"))
        self.assertEqual(self.decisions(6), [("k" * 40, "reject", "split it", None)])

    def test_two_rejects_at_once_send_one_message(self):
        self.subscribe(5, 1)
        send, second = self.fx.send, []

        def sending(address, text):  # the other decide lands while this one sends
            second.append(second or self.decide(5, "h1", "reject", "the other reason"))
            return send(address, text)
        self.fx.send = sending
        self.assertEqual(self.decide(5, "h1", "reject", "split it"), {"recorded": True, "told": "a5/s1"})
        self.assertEqual(second[0]["recorded"], False)
        self.assertEqual([e.split("\n")[0].rsplit(": ", 1)[1] for e in self.sends(5)], ["split it"])
        self.assertEqual(self.decisions(5), [("h1", "reject", "split it", "a5/s1")])

    def test_a_pass_while_cos_decide_sends_its_reject_does_not_send_it_too_whatever_the_ack_delay(self):
        self.subscribe(8, 1)
        send, passed = self.fx.send, []

        def slow(address, text):  # a pass lands while this send is out, past the ack delay (2 s) since the record
            if not passed:
                passed.append(self.t)
                self.later(5)
            return send(address, text)
        self.fx.send = slow
        with mock.patch.dict(os.environ, COS_ACK_S="2"):
            self.assertEqual(self.decide(8, "h1", "reject", "split it"), {"recorded": True, "told": "a8/s1"})
        self.assertEqual((len(passed), len(self.sends(8))), (1, 1))

    def test_a_reject_tries_no_subscriber_that_declined_while_an_earlier_send_was_out(self):
        self.subscribe(9, 1, 2)
        send = self.fx.send

        def first_fails(address, text):  # session 2 declines while the send to session 1 is out, which then fails
            if address == "a9/s1":
                wakes.decline(URL.format(9), conv(9, 2), now=self.t)
                send(address, text)
                return False
            return send(address, text)
        self.fx.send = first_fails
        self.assertEqual(self.decide(9, "h1", "reject", "split it"), {"recorded": True, "told": None})
        self.assertEqual([e.split(" ", 2)[1] for e in self.sends(9)], ["a9/s1"])

    def test_a_reject_left_unsent_is_kept_past_the_last_20_decisions_until_it_goes(self):
        self.subscribe(7, 1)
        self.put(7, lambda st: st.update(decisions=[{"sha": "r1", "verdict": "reject", "reason": "split it",
                                                     "at": wakes.iso(self.t), "told": None}]))
        for n in range(wakes.KEPT):
            self.decide(7, "n1", "note", f"note {n}")
        self.assertEqual((len(self.decisions(7)), self.decisions(7)[0]), (wakes.KEPT, ("r1", "reject", "split it", None)))
        self.later(600)
        [sent] = self.sends(7)
        self.assertTrue(sent.startswith(f"send a7/s1 cos decide: the human rejected your PR {URL.format(7)} @ r1: "
                                        "split it\n"), sent)
        self.assertEqual(self.decisions(7)[0], ("r1", "reject", "split it", "a7/s1"))


if __name__ == "__main__":
    unittest.main()
