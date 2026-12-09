import os
import sys
import threading
import time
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

    def test_a_decide_that_reached_nobody_and_whose_receipt_fails_leaves_the_reject_to_the_loop_alone(self):
        self.subscribe(10, 1)
        self.fx.failing.add("a10/s1")
        item, locked = {"pr": URL.format(10), "sha": "p" * 40}, wakes.Error(f"{wakes.db_path()}: database is locked")
        with mock.patch.object(wakes, "Effects", return_value=self.fx), \
                mock.patch.object(wakes, "marked", side_effect=locked):
            got = review_queue.act_watch(item, "watch:ready:o/r#10", "reject", "split it")
        self.assertEqual(got, (1, f"recorded in {URL.format(10)}'s PR doc: reject watch:ready:o/r#10\n"
                                  f"cos decide: no subscriber of {URL.format(10)} was reached, and that is not recorded "
                                  f"({locked}), so cos serve's loop tries the rejection again 10 minutes on"))
        self.assertEqual(self.decisions(10), [("p" * 40, "reject", "split it", None)])

    def test_a_decide_whose_reject_a_pass_sent_and_20_notes_pushed_out_says_who_was_told_is_unknown(self):
        # A pass sends the reject while cos decide waits on its send lock, and 20 notes since push its record out of
        # the doc: cos decide sends it to nobody again and says it cannot know who got it, not that nobody did.
        self.subscribe(11, 1)
        url, item, got, decide = URL.format(11), {"pr": URL.format(11), "sha": "q" * 40}, [], wakes.decide
        row = {"sha": item["sha"], "verdict": "reject", "reason": "split it", "at": wakes.iso(self.t), "told": None}
        with mock.patch.object(wakes, "decide", lambda *a: decide(*a, fx=self.fx, now=self.t)):
            with wakes.sending(url, "decisions", row):
                worker = threading.Thread(target=lambda: got.append(
                    review_queue.act_watch(item, "watch:ready:o/r#11", "reject", "split it")))
                worker.start()
                for _ in range(500):
                    if self.state(11).get("decisions"):
                        break
                    time.sleep(0.01)
                wakes.receipt(url, "decisions", row, told="a11/s1")
                for n in range(wakes.KEPT):
                    decide(url, "n1", "note", f"note {n}", fx=self.fx, now=self.t)
            worker.join(30)
        self.assertEqual((got, self.sends(11)), ([(1, (
            f"recorded in {url}'s PR doc: reject watch:ready:o/r#11\ncos decide: who was told is unknown: cos serve's "
            f"loop took the rejection while this waited, sending it or finding no active subscriber, and {url}'s PR "
            "doc keeps its record no more, so it is not sent again"))], []))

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
        self.assertEqual((len(self.decisions(7)), self.decisions(7)[0]),
                         (wakes.KEPT + 1, ("r1", "reject", "split it", None)), "the last 20 and the older one still owed")
        self.later(600)
        [sent] = self.sends(7)
        self.assertTrue(sent.startswith(f"send a7/s1 cos decide: the human rejected your PR {URL.format(7)} @ r1: "
                                        "split it\n"), sent)
        self.assertEqual([d[0] for d in self.decisions(7)], ["n1"] * wakes.KEPT, "sent, it leaves the last 20")
        self.assertEqual(self.decide(7, "r1", "approve")["recorded"], True)

    def test_an_older_reject_left_unsent_displaces_none_of_the_last_20_decisions(self):
        # An old reject not sent yet, a newer one sent, then 19 notes: the newer one is among the last 20, so it stays
        # and an approve at its head is still refused.
        self.subscribe(13, 1)
        row = {"verdict": "reject", "reason": "split it", "at": wakes.iso(self.t)}
        self.put(13, lambda st: st.update(decisions=[dict(row, sha="r1", told=None), dict(row, sha="r2", told="a13/s1")]))
        for n in range(wakes.KEPT - 1):
            self.decide(13, "n1", "note", f"note {n}")
        self.assertEqual([d[0] for d in self.decisions(13)], ["r1", "r2", *["n1"] * (wakes.KEPT - 1)])
        self.assertEqual(self.decide(13, "r2", "approve")["recorded"], False)

    def test_a_pass_while_cos_decide_still_sends_its_reject_past_the_10_minutes_sends_none_of_it(self):
        # cos decide's send to session 1 is still out past the 10 minutes a pass waits, then fails, and it goes on to
        # session 2: the pass that lands meanwhile finds the reject's send lock held and sends nothing.
        self.subscribe(14, 1, 2)
        send, passed = self.fx.send, []

        def slow(address, text):
            if address == "a14/s1" and not passed:
                passed.append(self.t)
                self.later(wakes.CLAIM_S + 60)
                return False
            return send(address, text)
        self.fx.send = slow
        self.assertEqual(self.decide(14, "h1", "reject", "split it"), {"recorded": True, "told": "a14/s2"})
        self.assertEqual(([e.split(" ", 2)[1] for e in self.sends(14)], len(passed)), (["a14/s2"], 1))
        self.assertEqual(self.decisions(14), [("h1", "reject", "split it", "a14/s2")])

    def test_a_cos_decide_that_waits_on_its_rejects_send_lock_sends_nothing_once_a_pass_sent_it(self):
        self.subscribe(15, 1)
        url, got = URL.format(15), []
        row = {"sha": "h1", "verdict": "reject", "reason": "split it", "at": wakes.iso(self.t), "told": None}
        with wakes.sending(url, "decisions", row):  # a pass holds it while it sends, then records who it told
            worker = threading.Thread(target=lambda: got.append(self.decide(15, "h1", "reject", "split it")))
            worker.start()
            for _ in range(500):
                if self.state(15).get("decisions"):
                    break
                time.sleep(0.01)
            wakes.receipt(url, "decisions", row, told="a15/s1")
        worker.join(30)
        self.assertEqual((got, self.sends(15)), ([{"recorded": True, "told": "a15/s1"}], []))

    def test_a_reject_goes_to_no_subscriber_that_went_offline_or_declined_before_its_send(self):
        # Session 2 ends while the send to session 1 is out, which fails; session 3 declines while Reason looks up its
        # address: neither is sent the reject.
        self.subscribe(16, 1, 2, 3)
        send, address = self.fx.send, self.fx.address

        def first_fails(to, text):
            if to == "a16/s1":
                list(wakes.session(conv(16, 2), False, now=self.t))
                send(to, text)
                return False
            return send(to, text)

        def declining(c):
            if c == conv(16, 3):
                wakes.decline(URL.format(16), c, now=self.t)
            return address(c)
        self.fx.send, self.fx.address = first_fails, declining
        self.assertEqual(self.decide(16, "h1", "reject", "split it"), {"recorded": True, "told": None})
        self.assertEqual([e.split(" ", 2)[1] for e in self.sends(16)], ["a16/s1"])
        self.assertEqual(self.decisions(16), [("h1", "reject", "split it", "")])

    def test_a_reject_goes_to_a_subscriber_that_took_the_pr_while_reason_looked_up_the_only_one_it_had(self):
        # Session 2 takes the PR and session 1 declines while Reason looks up session 1's address: the reject tries
        # session 2, which the doc read again holds active, and records it told.
        self.subscribe(18, 1)
        address = self.fx.address

        def taking(c):
            if c == conv(18, 1):
                self.live(18, 2)
                wakes.subscribe(URL.format(18), sub(18, 2), take=True, now=self.t)
                wakes.decline(URL.format(18), c, now=self.t)
            return address(c)
        self.fx.address = taking
        self.assertEqual(self.decide(18, "h1", "reject", "split it"), {"recorded": True, "told": "a18/s2"})
        self.assertEqual(([e.split(" ", 2)[1] for e in self.sends(18)], self.decisions(18)),
                         (["a18/s2"], [("h1", "reject", "split it", "a18/s2")]))

    def test_a_decide_whose_read_fails_after_its_record_says_the_reject_stands_unsent(self):
        self.subscribe(17, 1)
        item, broke = {"pr": URL.format(17), "sha": "m" * 40}, wakes.Error(f"{wakes.db_path()}: disk I/O error")
        with mock.patch.object(wakes, "Effects", return_value=self.fx), \
                mock.patch.object(wakes, "read_pr", side_effect=broke):
            got = review_queue.act_watch(item, "watch:ready:o/r#17", "reject", "split it")
        self.assertEqual(got, (1, f"recorded in {URL.format(17)}'s PR doc: reject watch:ready:o/r#17\n"
                                  f"cos decide: the rejection is not sent ({broke}), so cos serve's loop sends it 10 "
                                  "minutes on"))
        self.assertEqual((self.decisions(17), self.sends(17)), ([("m" * 40, "reject", "split it", None)], []))


if __name__ == "__main__":
    unittest.main()
