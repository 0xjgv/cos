import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wake_harness import URL, Wakes, conv, sub  # noqa: E402

import prstate  # noqa: E402
import wakes  # noqa: E402

KINDS = ("close", "close_idle")


class Closes(Wakes):
    """A Wakes mixin for the lead's auto-close: PR n's lead is session 1 (a push), its watcher session 2, and the fake
    deliver answers each close request from fx.closes. Each close request is kept with the clock it went at."""

    def setUp(self):
        super().setUp()
        self.went = []
        self.fx.during = lambda r: self.went.append(self.t) if any(k in r for k in KINDS) else None

    def ended(self, n, *ks, state="MERGED", live=True):
        """PR n's sessions ks subscribe (live or gone), then a read finds it state."""
        for k in ks:
            self.live(n, k, live)
            self.call_subscribe(n, sub(n, k, via="push" if k == 1 else "watch"))
        self.observe(n, state=state, flags=())

    def answers(self, n, kind, text):
        self.fx.closes[(kind, conv(n, 1))] = text

    def asked(self, n, k=1):
        """(kind, its result, the clock it went at) of each close request for PR n's session k, in order."""
        got = [(next(x for x in KINDS if x in r["request"]), r["reply"]["result"], at)
               for r, at in zip([r for r in self.fx.requests if any(x in r["request"] for x in KINDS)], self.went)
               if r["request"]["conv"] == conv(n, k) and URL.format(n) in (r["request"].get("close"),
                                                                            r["request"].get("close_idle"))]
        return got

    def kinds(self, n, k=1):
        return [(kind, result) for kind, result, _ in self.asked(n, k)]

    def close(self, n, k=1):
        return (self.mine(n, k) or {}).get("close")

    def notices(self, n):
        return [r["request"] for r in self.deliveries(n)]

    def bound(self, n, by):
        """PR n's lead's close now carries the bound by, as a retry late in its chain does."""
        self.put(n, lambda st: st["sessions"][conv(n, 1)]["close"].update(by=by))


class CloseAtOnceTests(Closes, unittest.TestCase):
    """A lead's task closed as soon as its pane reads that its turn is over after it was told its PR ended; the bound,
    an ack delay after that, is 600 s here, so no close waits it out."""
    ACK_S = "600"

    def test_a_merged_prs_idle_lead_is_closed_right_after_its_end_notice_and_its_watcher_is_not(self):
        url, lead, watcher = URL.format(801), conv(801, 1), conv(801, 2)
        closed = f"closed t801: {url} MERGED, state=done"
        nothing = f"no open task here has {watcher} as the lead of {url}; nothing to close"
        self.answers(801, "close_idle", f"delivered: {closed}")
        self.fx.closes[("close_idle", watcher)] = f"delivered: {nothing}"
        self.ended(801, 1, 2)
        notice = f"cos: o/r#801 {url} merged; nothing more comes for it. Carry on with what waited on it, if anything."
        self.assertEqual(sorted((r["conv"], r["packet"], r["resume"], r["fyi"]) for r in self.notices(801)),
                         [(lead, notice, False, url), (watcher, notice, False, url)])
        told = self.state(801)["told"]
        for k, why in ((1, closed), (2, nothing)):
            [request] = [r["request"] for r in self.fx.requests if r["request"].get("close_idle") == url
                         and r["request"]["conv"] == conv(801, k)]
            self.assertEqual({key: v for key, v in request.items() if key != "id"},
                             {"conv": conv(801, k), "close_idle": url, "notice": "delivered",
                              "pane": f"block:801-{k}", "end": told[conv(801, k)]})
            got = self.close(801, k)
            self.assertEqual((got["result"], got["why"], got["due"]), ("delivered", why, None))
            self.assertLess(got["at"] - prstate.epoch(got["told"]), 60, "closed right after its notice, not 600 s on")
        self.assertEqual(self.kinds(801), [("close_idle", "delivered")])
        # A later pass asks nothing again.
        self.later(600)
        self.later(600)
        self.assertEqual((len(self.asked(801, 1)), len(self.asked(801, 2))), (1, 1))

    def test_a_working_hung_or_unread_lead_is_busy_and_asked_again_a_minute_later(self):
        self.answers(810, "close_idle", "busy: lead-810's pane reads working, so cos close waits for its turn to end")
        self.ended(810, 1)
        got = self.close(810)
        self.assertEqual((got["busy"], got["due"], got["try"], "result" in got), (1, self.t + 60, 1, False),
                         "a busy answer is not kept and uses up no try")
        self.later(59)
        self.assertEqual(self.kinds(810), [("close_idle", "busy")])
        self.later(1)
        self.assertEqual(self.kinds(810), [("close_idle", "busy")] * 2)
        self.assertEqual((self.close(810)["busy"], self.close(810)["try"]), (2, 1))

    def test_a_busy_chain_ends_once_the_lead_is_told_again_or_its_pr_reopens(self):
        self.answers(813, "close_idle", "busy: lead-813's pane reads working, so cos close waits for its turn to end")
        self.ended(813, 1, state="CLOSED")
        first = self.state(813)["told"][conv(813, 1)]
        self.observe(813, "c2")
        self.assertNotIn("told", self.state(813))
        self.later(60)
        self.assertEqual((self.kinds(813), self.close(813)), ([("close_idle", "busy")], None), "the reopen retired it")
        # Closed again: a new end, told again, starts its own close.
        self.t += 1
        self.observe(813, "c3", state="CLOSED", flags=())
        self.assertNotEqual(self.close(813)["told"], first)
        self.assertEqual(self.kinds(813), [("close_idle", "busy")] * 2)

    def test_a_retry_closes_at_the_bound_it_carries_not_one_rebuilt_from_told(self):
        self.answers(817, "close_idle", "busy: its pane reads working")
        self.ended(817, 1)
        # Late in its chain: its bound 120 s off, while told and the ack delay put one 600 s off.
        by = self.t + 120
        self.bound(817, by)
        self.later(60)
        self.later(60)
        self.assertEqual(self.kinds(817), [("close_idle", "busy"), ("close_idle", "busy"), ("close", "delivered")])
        self.assertGreaterEqual(self.asked(817)[-1][2], by, "no close before the bound")
        self.assertEqual(self.close(817)["result"], "delivered")

    def test_the_first_reap_carries_the_bound_an_ack_delay_after_pr_report_took_the_notice(self):
        self.answers(822, "close_idle", "busy: its pane reads working")
        self.ended(822, 1)
        got = self.close(822)
        told = prstate.epoch(got["told"])
        self.assertTrue(told + 600 <= got["by"] < told + 601, got)
        self.later(60)
        self.assertEqual((self.close(822)["by"], self.close(822)["busy"]), (got["by"], 2), "the busy retry keeps it")

    def test_a_resumed_answer_to_close_idle_is_unknown_and_asked_again_at_a_far_bound(self):
        self.answers(821, "close_idle", "busy: its pane reads working")
        self.ended(821, 1)
        # A bound farther off than an ack delay, as one set before COS_ACK_MIN was cut.
        by = self.t + 1200
        self.bound(821, by)
        self.answers(821, "close_idle", "resumed: a session resumed")
        self.later(60)
        got = self.close(821)
        self.assertEqual((got["result"], got["why"], got["try"], got["due"]), ("unknown", "a session resumed", 2, by),
                         "asked again at the bound, not an ack delay on")
        self.assertEqual(self.popups(821), [])

    def test_an_unknown_answer_before_the_bound_is_asked_again_at_the_bound_not_an_ack_delay_on(self):
        self.answers(819, "close_idle", "busy: its pane reads working")
        self.ended(819, 1)
        by = self.t + 120
        self.bound(819, by)
        self.answers(819, "close_idle", "unknown: no ledger here")
        self.later(60)
        self.assertEqual(self.close(819)["due"], by)
        self.later(60)
        self.assertEqual(self.kinds(819), [("close_idle", "busy"), ("close_idle", "unknown"), ("close", "delivered")])
        self.assertGreaterEqual(self.asked(819)[-1][2], by, "no close before the bound")
        self.assertEqual((self.close(819)["result"], self.close(819)["try"]), ("delivered", 2))
        self.assertEqual(self.popups(819), [])


    def test_an_ended_pr_is_not_pruned_while_a_close_is_due_and_goes_once_it_is_answered(self):
        # The PR ended 25 s short of a week ago, as the cutover can carry it; its close, answered unknown (the close ran
        # and its driver item failed), is asked again at its bound, 600 s on: the PR stays until that answer, then goes
        # in the pass that took it.
        self.answers(824, "close_idle", "unknown: closed t824; the ledger item to its driver failed too")
        self.ended(824, 1)
        by = self.close(824)["due"]
        self.put(824, lambda st: st["ended"].update(at=wakes.iso(self.t - wakes.PRUNE_S + 25)))
        self.later(30)
        self.assertEqual(self.close(824)["due"], by)
        self.later(600)
        self.assertEqual((self.kinds(824), self.state(824)), ([("close_idle", "unknown"), ("close", "delivered")], {}))

    def test_a_reopen_retires_a_close_left_unknown_so_no_close_by_hand_pop_up_comes(self):
        self.answers(823, "close_idle", "unknown: no ledger here")
        self.ended(823, 1, state="CLOSED")
        self.assertEqual((self.close(823)["result"], self.close(823)["try"]), ("unknown", 2))
        self.observe(823, "c2", flags=())
        self.later(600)
        self.later(600)
        self.assertEqual((self.close(823), self.kinds(823), self.popups(823)), (None, [("close_idle", "unknown")], []))


class AutoCloseTests(Closes, unittest.TestCase):
    """A lead's task closed after it was told its PR ended, at the bound, an ack delay (4 s here) after that, at the
    latest."""
    ACK_S = "4"

    def test_a_working_lead_is_closed_at_the_bound_whatever_its_pane_reads(self):
        self.answers(814, "close_idle", "busy: lead-814's pane reads working, so cos close waits for its turn to end")
        self.ended(814, 1)
        by = self.close(814)["by"]
        self.later(4)
        self.assertEqual(self.kinds(814), [("close_idle", "busy"), ("close", "delivered")])
        self.assertGreaterEqual(self.asked(814)[-1][2], by, "the plain close goes at the bound, or later")

    def test_busy_answers_close_idle_only_and_use_up_no_try(self):
        # busy to a plain close is no answer a close takes, so it reads unknown.
        for kind in ("close_idle", "close"):
            self.answers(816, kind, "busy: its pane reads working")
        self.ended(816, 1)
        for _ in range(4):
            self.later(4)
        self.assertEqual(self.kinds(816), [("close_idle", "busy")] + [("close", "busy")] * 3)
        self.assertEqual((self.close(816)["result"], self.close(816)["try"]), ("unknown", 3))
        [popup] = self.popups(816)
        self.assertIn(f"{URL.format(816)} ended, and the task {conv(816, 1)} leads on it was not closed here: its pane "
                      "reads working; run cos close <task> by hand", popup)

    def test_a_closed_prs_gone_lead_is_dropped_after_the_fallback(self):
        url = URL.format(802)
        self.answers(802, "close_idle", f"delivered: closed t802: {url} CLOSED, state=dropped")
        self.ended(802, 1, state="CLOSED", live=False)
        self.assertEqual(self.state(802)["told"].keys(), {conv(802, 1)}, "a gone lead counts as told")
        [request] = [r["request"] for r in self.fx.requests if r["request"].get("close_idle") == url]
        self.assertEqual(request["notice"], "gone")
        self.assertEqual(self.close(802)["why"], f"closed t802: {url} CLOSED, state=dropped")

    def test_a_dirty_worktree_stays_and_the_driver_gets_one_item_naming_why(self):
        why = "cos-close: t803: worktree /w/803/1 has uncommitted changes"
        self.answers(803, "close_idle", f"failed: {why}")
        self.ended(803, 1)
        got = self.close(803)
        self.assertEqual((got["result"], got["why"], got["due"]), ("failed", why, None))
        self.later(4)
        self.later(4)
        self.assertEqual((self.close(803), len(self.asked(803)), self.popups(803)), (got, 1, []),
                         "a later pass reruns no refused close")

    def test_a_close_its_machine_cannot_answer_reaps_again_then_pops_up_the_human(self):
        why = "a ledger board could not be read, so its lead task is unknown"
        for kind in ("close_idle", "close"):
            self.answers(804, kind, f"unknown: {why}")
        self.ended(804, 1)
        for _ in range(3):
            self.later(4)
        self.assertEqual(self.kinds(804), [("close_idle", "unknown"), ("close", "unknown"), ("close", "unknown")])
        [popup] = self.popups(804)
        self.assertIn(f"{URL.format(804)} ended, and the task {conv(804, 1)} leads on it was not closed here: {why}",
                      popup)
        self.later(4)
        self.assertEqual(len(self.popups(804)), 1)

    def test_a_close_whose_lead_declines_after_an_unknown_answer_is_asked_again_and_its_last_pops_up_nothing(self):
        # deliver gives a close that ran its result again, so a retry writes only its driver item: a decline once the
        # close went cancels no retry, and withholds only the pop-up at their end.
        for kind in KINDS:
            self.answers(806, kind, "unknown: a ledger board could not be read")
        self.ended(806, 1)
        self.assertEqual((self.close(806)["result"], self.close(806)["try"]), ("unknown", 2))
        self.decline(806, 1)
        for _ in range(3):
            self.later(4)
        self.assertEqual((self.kinds(806), self.close(806)["result"], self.close(806)["due"], self.popups(806)),
                         ([("close_idle", "unknown"), ("close", "unknown"), ("close", "unknown")], "unknown", None, []))

    def test_a_close_that_ran_while_its_lead_declined_files_its_driver_item_at_its_retry(self):
        # The close ran and its driver item failed while the lead declined: the retry goes, and deliver writes the item.
        self.answers(825, "close_idle", "unknown: closed t825; the ledger item to its driver failed too")
        went = self.fx.during

        def declining(r):
            went(r)
            if "close_idle" in r:
                wakes.decline(URL.format(825), conv(825, 1), now=self.t)
        self.fx.during = declining
        self.ended(825, 1)
        self.fx.during = went
        self.answers(825, "close", "delivered: closed t825")
        for _ in range(2):
            self.later(4)
        self.assertEqual((self.kinds(825), self.close(825)["result"], self.popups(825)),
                         ([("close_idle", "unknown"), ("close", "delivered")], "delivered", []))

    def test_a_lead_that_declines_while_its_last_close_is_out_pops_up_nothing(self):
        for kind in ("close_idle", "close"):
            self.answers(807, kind, "unknown: a ledger board could not be read")
        went = self.fx.during

        def declining(r):
            went(r)
            if len(self.went) == wakes.REAPS:
                wakes.decline(URL.format(807), conv(807, 1), now=self.t)
        self.fx.during = declining
        self.ended(807, 1)
        for _ in range(3):
            self.later(4)
        self.assertEqual((self.kinds(807), self.close(807)["result"], self.close(807)["due"], self.popups(807)),
                         ([("close_idle", "unknown"), ("close", "unknown"), ("close", "unknown")], "unknown", None, []))

    def test_a_close_left_unknown_whose_lead_declined_before_its_pop_up_went_pops_up_nothing(self):
        for kind in ("close_idle", "close"):
            self.answers(808, kind, "unknown: a ledger board could not be read")
        self.fx.failing.add("--notify")
        self.ended(808, 1)
        for _ in range(2):
            self.later(4)
        self.assertEqual((self.kinds(808)[-1], self.close(808)["try"], len(self.popups(808))), (("close", "unknown"), 3, 1))
        self.fx.failing.discard("--notify")
        self.decline(808, 1)
        self.later(4)
        self.assertEqual(len(self.popups(808)), 1)

    def test_an_ended_pr_is_not_pruned_while_its_close_by_hand_pop_up_is_owed(self):
        for kind in KINDS:
            self.answers(809, kind, "unknown: a ledger board could not be read")
        self.fx.failing.add("--notify")
        self.ended(809, 1)
        for _ in range(2):
            self.later(4)
        self.assertEqual((self.close(809)["try"], self.close(809)["due"], len(self.popups(809))), (3, None, 1))
        self.put(809, lambda st: st["ended"].update(at=wakes.iso(self.t - wakes.PRUNE_S)))
        self.later(4)
        self.assertEqual(len(self.popups(809)), 2, "kept, and its pop-up tried again")
        self.fx.failing.discard("--notify")
        self.later(4)
        self.assertEqual((len(self.popups(809)), self.close(809)["popped"]), (3, True))
        self.later(4)
        self.assertEqual(self.state(809), {})

    def test_a_live_lead_its_end_notice_did_not_reach_goes_to_the_driver_unclosed(self):
        url = URL.format(805)
        why = (f"{conv(805, 1)} did not get the end notice of {url}; look at what it is doing, then run cos close t805 "
               "when it is safe")
        self.answers(805, "close_idle", f"failed: {why}")
        self.fx.failing.add("a805/s1")
        self.ended(805, 1)
        self.assertIn(conv(805, 1), self.state(805)["told"], "a failed notice is given up, as before")
        [request] = [r["request"] for r in self.fx.requests if r["request"].get("close_idle") == url]
        self.assertEqual(request["notice"], "missed")
        self.assertEqual((self.close(805)["result"], self.close(805)["why"]), ("failed", why))


if __name__ == "__main__":
    unittest.main()
