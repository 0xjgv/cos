import contextlib
import io
import json
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wake_harness import COMMENT, E2E, THREAD, UNIT, URL, Moving, Wakes, after_do, conv, footer, pr_facts, pr_state, sub  # noqa: E402

import effects  # noqa: E402
import prstate  # noqa: E402
import review_queue  # noqa: E402
import rules  # noqa: E402
import wakes  # noqa: E402


DOGHOUSE = "https://github.com/Corgea/doghouse/pull/3031"  # as GitHub writes it; cos stores it in lower case


def doghouse(**more):
    """What observed builds DOGHOUSE's packet from, at head eb2f0ca, with the threads, comments and checks more gives."""
    return dict(pr_state(3031, url=DOGHOUSE, sha="eb2f0ca" + "0" * 33, **more), key=DOGHOUSE.lower())


def thread(path, line, body, url):
    return {"id": f"PRRT_{path}:{line}", "seen": "", "path": path, "line": line, "author": "corgea-security", "body": body, "url": url,
            "people": ["rev"]}


class WakeTextTests(unittest.TestCase):
    """The whole text of a wake, as effects.packet and wakes.wake_text build it."""
    KEY = DOGHOUSE.lower()

    def wake(self, s, nxt="none"):
        return wakes.wake_text(effects.packet(s), nxt)

    def test_a_wake_says_each_thing_once(self):
        s = doghouse(
            flags=("review-threads", "pr-comments"),
            threads=[thread("heeler/services/malware_alerts.py", 366, "high: Filtered malware webhooks lose the projects "
                            "list they match on", DOGHOUSE + "#discussion_r4975249988"),
                     thread("api/views/core.py", 2897, "high: SCM scan APIs now serialize a None triggered_by",
                            DOGHOUSE + "#discussion_r4975250132"),
                     thread("heeler/services/malware_alerts.py", 457, "nitpick: Payload failures retry forever and can "
                            "duplicate a fan-out", DOGHOUSE + "#discussion_r4975250256")],
            comments=[{"kind": "review", "id": "R1", "author": "corgea-security", "bot": True,
                       "body": "Automated review risk: 4/5.", "url": DOGHOUSE + "#pullrequestreview-6407642058"}])
        self.assertEqual(self.wake(s), """\
WAKE review-threads+pr-comments · https://github.com/corgea/doghouse/pull/3031 @ eb2f0ca
thread: heeler/services/malware_alerts.py:366 corgea-security: high: Filtered malware webhooks lose the projects list \
they match on #discussion_r4975249988
thread: api/views/core.py:2897 corgea-security: high: SCM scan APIs now serialize a None triggered_by \
#discussion_r4975250132
thread: heeler/services/malware_alerts.py:457 corgea-security: nitpick: Payload failures retry forever and can \
duplicate a fan-out #discussion_r4975250256
review: corgea-security: Automated review risk: 4/5. #pullrequestreview-6407642058
do: reply to and resolve each thread; answer each PR comment; push once, end your turn.
no push: cos ack <url> "<why>" (--ask asks your human) · stop: cos unwatch <url>""")

    def test_the_next_line_is_there_only_when_a_next_subscriber_is(self):
        s = doghouse()
        self.assertEqual(after_do(self.wake(s, "me/s2")), ["next if you don't answer: me/s2", *footer()])
        self.assertEqual(after_do(self.wake(s)), footer())

    def test_an_items_url_shortens_only_under_the_prs_own(self):
        job = "https://github.com/Corgea/doghouse/actions/runs/1/job/2"
        other = "https://github.com/Corgea/other/pull/3031#discussion_r2"
        longer = "https://github.com/Corgea/doghouse/pull/30312#discussion_r3"
        s = doghouse(flags=("ci-failed", "review-threads"), checks={"failed": [{"name": "tests", "url": job}]},
                     threads=[thread("a.py", n, "x", url) for n, url in enumerate(
                         ("https://github.com/CORGEA/Doghouse/pull/3031#discussion_r1", other, longer))])
        with mock.patch.object(prstate, "log_tail", lambda *a: []):
            lines = self.wake(s).split("\n")
        self.assertEqual([line.rsplit(" ", 1)[1] for line in lines[1:5]], [job, "#discussion_r1", other, longer])

    def test_a_packet_that_cannot_be_built_falls_back_to_cos_pr_under_the_same_header_and_footer(self):
        with mock.patch.object(prstate, "packet", side_effect=KeyError("checks")):
            self.assertEqual(self.wake(doghouse()), f"""\
WAKE ci-failed · {self.KEY} @ eb2f0ca
do: run cos pr "$LEDGER_AS" and fix what it shows; push once, end your turn.
no push: cos ack <url> "<why>" (--ask asks your human) · stop: cos unwatch <url>""")


class PRWakeTests(Wakes, unittest.TestCase):
    def test_a_renamed_repos_wake_names_the_url_cos_holds_the_pr_by(self):
        new = "https://github.com/o/renamed/pull/102"  # GitHub's reply to a read of the old name
        self.subscribe(102, 1)
        self.observe(102, url=new, flags=("review-threads",), threads=[thread("a.py", 3, "x", new + "#discussion_r1")])
        self.assertEqual(self.sends(102)[0].split("\n")[:2], [
            f"send a102/s1 WAKE review-threads · {URL.format(102)} @ aaaaaaa",
            f"thread: a.py:3 corgea-security: x {new}#discussion_r1"],
            "cos ack and cos unwatch take only the header's URL, which the thread's is not under")

    def test_the_first_subscriber_gets_one_send_naming_the_fallback(self):
        self.subscribe(101, 1, 2)
        s = self.observe(101)
        got = self.sends(101)
        self.assertEqual(len(got), 1)
        lines = got[0].split("\n")
        self.assertTrue(lines[0].startswith(f"send a101/s1 WAKE ci-failed · {URL.format(101)} @ aaaaaaa"), lines[0])
        self.assertEqual(after_do(got[0]), footer("a101/s2"))
        st = self.state(101)
        self.assertEqual((st["owner"], st["delivered"], st["pending"]["to"]),
                         (conv(101, 1), {s["wake_key"]: conv(101, 1)}, conv(101, 1)))
        self.assertEqual((st["pending"]["key"], st["pending"]["due"]), (s["wake_key"], self.t + 600), "one deadline")
        self.observe(101, "c2")
        self.assertEqual(len(self.sends(101)), 1)
        self.assertEqual(self.state(101)["pending"], st["pending"])

    def test_a_new_wake_key_goes_to_the_same_owner(self):
        self.subscribe(102, 1, 2)
        self.observe(102)
        self.observe(102, "c2", sha="bbbbbbb2")
        self.assertEqual([e.split()[1] for e in self.sends(102)], ["a102/s1", "a102/s1"])
        self.assertEqual(self.state(102)["owner"], conv(102, 1))

    def test_the_last_20_deliveries_are_kept_in_the_order_they_went(self):
        # 21 heads whose names sort the other way from when they went: the oldest goes, the 20th stays.
        self.subscribe(115, 1)
        for i in range(21):
            self.observe(115, sha=f"{30 - i}aaaaaa")
        self.assertEqual(len(self.sends(115)), 21)
        self.observe(115, sha="11aaaaaa")
        self.assertEqual(len(self.sends(115)), 21, "the 20th went and is kept")
        self.observe(115, sha="30aaaaaa")
        self.assertEqual(len(self.sends(115)), 22, "the first went past the last 20")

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
                                  st.update(delivered={old: conv(107, 1)})))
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
        self.fx.failing.add("a103/s1")
        self.observe(103)
        self.assertEqual([e.split()[1] for e in self.sends(103)], ["a103/s1", "a103/s2"])
        self.assertEqual(self.statuses(103), [("1", "offline", "deliver failed: send failed"), ("2", "active", None)])
        self.assertEqual(self.state(103)["owner"], conv(103, 2))
        self.assertEqual(after_do(self.sends(103)[1]), footer())

    def test_observe_derives_as_a_live_read_does_from_the_same_facts_last_read_and_wait(self):
        # A head first read with no checks an hour ago, then closed at another head: past its grace, ready, as cos
        # board --live derives it from the same last read and wait.
        facts = pr_facts(191, flags=(), review="APPROVED", checks={"rollup": "NONE"})
        since = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(self.t - 3600))
        last = dict(prstate.derive(dict(facts, state="CLOSED", sha="bbbbbbb2"), {}, self.t - 60), read_at=since)
        wait = {"sha": facts["sha"], "no_checks_since": since}
        self.put(191, lambda st: st.update(last=last, no_checks=wait))
        self.run_pass({URL.format(191): facts})
        stored, live = self.state(191)["last"], prstate.derive(facts, prstate.prior(last, wait), self.t)
        self.assertEqual({k: stored[k] for k in ("flags", "ready", "next", "wake_key", "no_checks_since")},
                         {k: live[k] for k in ("flags", "ready", "next", "wake_key", "no_checks_since")})
        self.assertEqual((stored["ready"], stored["no_checks_since"]), (True, since))

    def test_a_heads_no_checks_wait_lives_in_its_own_key_across_merged_and_closed_reads(self):
        none = {"flags": (), "review": "APPROVED", "checks": {"rollup": "NONE"}}
        hour_ago = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(self.t - 3600))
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
        # A lifecycle-only last read (no sha), or none: the key's wait at the open head is its own.
        none = {"flags": (), "review": "APPROVED", "checks": {"rollup": "NONE"}}
        hour_ago = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(self.t - 3600))
        for n, last in ((196, {"url": URL.format(196), "state": "OPEN", "read_at": hour_ago}), (197, None)):
            wait = {"sha": "aaaaaaa1", "no_checks_since": hour_ago}
            self.put(n, lambda st: st.update(no_checks=wait, **({"last": last} if last else {})))
            self.observe(n, "c1", **none)
            st = self.state(n)
            self.assertEqual((st["last"]["ready"], st["last"]["no_checks_since"], st["no_checks"]), (True, hour_ago, wait))

    def test_a_read_that_is_not_merged_after_a_merged_one_keeps_it_and_one_after_a_closed_one_reopens(self):
        none = {"flags": (), "review": "APPROVED", "checks": {"rollup": "NONE"}}
        hour_ago = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(self.t - 3600))
        merged = dict(prstate.derive(pr_facts(198, state="MERGED", flags=()), {}, self.t - 3600), read_at=hour_ago)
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
        hour_ago = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(self.t - 3600))
        self.observe(199, "c1", flags=(), review="APPROVED", no_checks_since=hour_ago, flags_since=hour_ago, ready=False,
                     viewer="me")
        st = self.state(199)
        self.assertNotIn("no_checks", st)
        self.assertEqual(([k for k in ("no_checks_since", "flags_since") if k in st["last"]], st["last"]["ready"],
                          st["last"]["viewer"]), ([], True, "me"))
        self.observe(199, "c2", flags=(), review="APPROVED", checks={"rollup": "NONE"})
        st = self.state(199)
        self.assertEqual((st["last"]["ready"], st["no_checks"]["no_checks_since"] != hour_ago), (False, True))

    def test_a_failed_who_read_changes_nothing(self):
        self.subscribe(104, 1, 2)
        self.fx.down = True
        self.observe(104)
        st = self.state(104)
        self.assertEqual(self.sends(104), [])
        self.assertEqual([k for k in ("owner", "delivered", "pending", "missed", "notified") if k in st], [])
        self.assertEqual(self.statuses(104), [("1", "active", None), ("2", "active", None)])
        self.fx.down = False
        self.backoff_due(104)
        self.observe(104, "c2")
        self.assertEqual(len(self.sends(104)), 1)

    def test_a_stale_push_does_not_ack(self):
        self.subscribe(123, 1, push={"sha": "c9", "at": 9})
        self.observe(123)
        self.call_subscribe(123, sub(123, 1, push={"sha": "c1", "at": 1}))
        self.assertIn("pending", self.state(123))
        self.assertEqual(self.state(123)["subscribers"][0]["push"], {"sha": "c9", "at": 9}, "the newest push stays")

    def test_a_ledger_subscribe_adds_a_missing_entry_and_changes_no_existing_one(self):
        self.subscribe(126, 1)
        before = self.state(126)["subscribers"]
        late = sub(126, 1, via="ledger", pane="block:old", cwd="/old", address="")
        self.assertEqual(self.call_subscribe(126, late), {"changed": False})
        self.assertEqual(self.state(126)["subscribers"], before, "the watchdog's late read never moves a live session")
        self.assertEqual(self.call_subscribe(126, sub(126, 2, via="ledger")), {"changed": True})
        self.assertEqual([(s["conv"], s["via"]) for s in self.state(126)["subscribers"]],
                         [(conv(126, 1), "watch"), (conv(126, 2), "ledger")])

    def test_facts_it_cannot_derive_a_state_from_fail_terminally_and_hold_nothing_up(self):
        facts = pr_facts(124)
        for bad in ({k: v for k, v in facts.items() if k != "checks"}, dict(facts, checks="none"),
                    dict(facts, state=None), dict(facts, state="DRAFT"), dict(facts, sha=None), dict(facts, sha="")):
            self.put(124, lambda st: st.update(due=0))
            with self.subTest(facts=bad), contextlib.redirect_stderr(io.StringIO()) as err:
                self.run_pass({URL.format(124): bad, URL.format(129): pr_facts(129)})
            self.assertIn(f"cos wakes: PR {URL.format(124)}: observed: ", err.getvalue())
            self.assertEqual(self.state(124)["due"], self.t + wakes.POLL, "its next read moves on")
            self.assertEqual(self.state(129)["last"]["sha"], "aaaaaaa1", "the pass reads the other PR")
        self.assertNotIn("last", self.state(124))
        self.observe(124)
        self.assertEqual(self.state(124)["last"]["flags"], ["ci-failed"])
        # A read with no head after a good one: last, its read_at and the head's no-checks wait stay as they were.
        self.observe(124, "c2", flags=(), checks={"rollup": "NONE"})
        before = self.state(124)
        self.assertEqual(before["no_checks"]["sha"], "aaaaaaa1")
        with contextlib.redirect_stderr(io.StringIO()):
            self.observe(124, "c3", sha="", flags=(), checks={"rollup": "NONE"})
        after = self.state(124)
        self.assertEqual({k: after.get(k) for k in ("last", "no_checks")}, {k: before[k] for k in ("last", "no_checks")})

    def test_a_subscriber_its_machine_cannot_reach_or_resume_is_offline(self):
        self.subscribe(110, 1)
        self.live(110, 1, live=False)
        self.observe(110)
        self.assertEqual(self.statuses(110), [("1", "offline", "deliver failed: no transcript here")])
        self.assertEqual([e.split()[1] for e in self.sends(110)], ["--notify"])
        self.assertIn("missed", self.state(110))

    def test_the_first_subscriber_back_gets_the_missed_packet(self):
        self.subscribe(111, 1, 2)
        self.live(111, 1, live=False)
        self.live(111, 2, live=False)
        s = self.observe(111)
        self.assertEqual(self.statuses(111), [("1", "offline", "deliver failed: no transcript here"),
                                              ("2", "offline", "deliver failed: no transcript here")])
        self.assertEqual(len(self.sends(111)), 1)
        pop = self.sends(111)[0]
        self.assertLess(pop.index("c111-1"), pop.index("c111-2"))
        self.live(111, 2)
        self.call_subscribe(111, sub(111, 2, push={"sha": "aaaaaaa1", "at": 9}))
        got = self.sends(111)
        self.assertEqual([e.split()[1] for e in got], ["--notify", "a111/s2"])
        self.assertIn("WAKE ci-failed", got[1])
        st = self.state(111)
        self.assertEqual((st["owner"], "missed" in st, st["delivered"][s["wake_key"]]), (conv(111, 2), False, conv(111, 2)))
        self.assertEqual(self.statuses(111), [("1", "offline", "deliver failed: no transcript here"), ("2", "active", None)])

    def test_a_subscriber_seen_live_returns_without_taking_over(self):
        self.subscribe(112, 1, 2)
        self.live(112, 1, live=False)
        self.subscribe(112, 3)
        self.live(112, 2, live=False)
        self.observe(112)
        gone = "deliver failed: no transcript here"
        three = [("1", "offline", gone), ("2", "offline", gone), ("3", "active", None)]
        self.assertEqual(self.statuses(112), three)
        self.assertEqual(self.state(112)["owner"], conv(112, 3))
        self.live(112, 1)
        self.observe(112, "c2", sha="bbbbbbb2")
        self.assertEqual(self.statuses(112), three)
        self.assertEqual([e.split()[1] for e in self.sends(112)], ["a112/s3", "a112/s3"])
        self.assertEqual(self.state(112)["owner"], conv(112, 3))

    def test_an_offline_entry_is_revived_when_the_walk_reaches_it(self):
        self.subscribe(134, 1, 2)
        self.live(134, 1, live=False)
        self.observe(134)
        self.assertEqual(self.statuses(134), [("1", "offline", "deliver failed: no transcript here"), ("2", "active", None)])
        self.live(134, 1)
        self.decline(134, 2)
        self.observe(134, "c2", sha="bbbbbbb2")
        self.assertEqual(self.statuses(134), [("1", "active", None), ("2", "declined", None)])
        self.assertEqual([e.split()[1] for e in self.sends(134)], ["a134/s2", "a134/s1"])
        self.assertEqual(self.state(134)["owner"], conv(134, 1))

    def test_an_ended_pr_tells_each_non_declined_subscriber_once(self):
        self.subscribe(113, 1, 2, 3)
        self.decline(113, 2)
        self.assertIn("due", self.state(113), "in the poll set")
        self.observe(113, state="MERGED", flags=())
        got = self.sends(113)
        self.assertEqual(sorted(e.split()[1] for e in got), ["a113/s1", "a113/s3"])
        want = f"cos: {URL.format(113)} merged; nothing more comes. Carry on with what waited on it, if anything."
        self.assertEqual([e.split(" ", 2)[2].strip() for e in got], [want] * 2)
        st = self.state(113)
        self.assertEqual(sorted(st["told"]), [conv(113, 1), conv(113, 3)])
        self.assertIn("at", st["ended"])
        self.assertNotIn("due", st, "once each is told, it leaves the poll set")
        self.observe(113, "c2", state="MERGED", flags=())
        self.assertEqual((len(self.sends(113)), self.state(113)["ended"]), (2, st["ended"]))
        # A merged PR never reopens: an open read taken before the merge that lands after it changes nothing.
        self.observe(113, "c3")
        self.assertEqual((self.state(113)["last"]["state"], sorted(self.state(113)["told"]), len(self.sends(113))),
                         ("MERGED", [conv(113, 1), conv(113, 3)], 2))

    def test_the_cutovers_end_notice_answered_unknown_goes_once_a_pass_at_its_own_time(self):
        # The end notice the cutover carried for a close left unfinished, to session 1, told already, goes unknown at
        # the pass that reads the PR merged, while Restate's own notice to session 2 goes, so the PR has not ended; no
        # read tells session 1 again, so the next pass does, and closes it at that end.
        self.subscribe(114, 1, 2)
        end = wakes.iso(self.t - 100)
        self.put(114, lambda st: st.update(last=pr_state(114, state="MERGED", flags=()), told={conv(114, 1): end},
                                           telling={conv(114, 1): end, conv(114, 2): end}))
        self.fx.replies[conv(114, 1)] = "unknown"
        self.observe(114, state="MERGED", flags=())
        self.assertEqual(([r["request"]["conv"] for r in self.deliveries(114)], self.state(114)["telling"]),
                         ([conv(114, 1), conv(114, 2)], {conv(114, 1): end}))
        del self.fx.replies[conv(114, 1)]
        self.later(1)
        self.assertEqual(([r["request"]["conv"] for r in self.deliveries(114)], self.state(114)["told"]),
                         ([conv(114, 1), conv(114, 2), conv(114, 1)], {conv(114, 1): end, conv(114, 2): end}))
        self.assertEqual([(r["request"]["conv"], r["request"]["end"]) for r in self.deliveries(114, close=True)],
                         [(conv(114, 2), end), (conv(114, 1), end)])

    def test_a_pass_whose_read_finds_the_pr_open_again_sends_none_of_its_end(self):
        # An end notice answered unknown goes again at the PR's next read that finds it merged or closed; this one finds
        # it open again and clears the end, so neither it nor a close goes.
        self.subscribe(161, 1)
        self.fx.replies[conv(161, 1)] = "unknown"
        self.observe(161, state="CLOSED", flags=())
        del self.fx.replies[conv(161, 1)]
        self.observe(161, "c2", flags=())
        self.assertEqual((len(self.deliveries(161)), self.deliveries(161, close=True)), (1, []))
        self.assertEqual([k for k in wakes.ENDS if k in self.state(161)], [])

    def test_a_late_end_report_after_the_pr_reopened_ends_nothing(self):
        self.subscribe(293, 1)
        url = URL.format(293)

        def reopen(r):  # the PR reopens while its end notice is out
            if r.get("fyi") and "telling" in self.state(293):
                self.fx.during = None
                wakes.observed(url, pr_facts(293), None, self.t, self.clock, self.fx)
        self.fx.during = reopen
        self.observe(293, "c1", state="CLOSED", flags=())
        st = self.state(293)
        self.assertEqual([k for k in ("ended", "told", "telling") if k in st], [])
        self.assertEqual(st["owner"], conv(293, 1), "the reopened PR wakes its subscriber")
        self.later(wakes.PRUNE_S)
        self.assertIn("subscribers", self.state(293), "no prune")

    def test_a_reviewer_past_the_head_is_re_requested_once_per_head(self):
        self.subscribe(130, 1)
        self.observe(130, flags=(), rerequest=["alice", "bob"])
        self.observe(130, "c2", flags=(), rerequest=["alice", "bob"])
        self.observe(130, "c3", sha="aaaaaaa2", flags=("review-threads",), rerequest=["alice"])
        post = "api -X POST repos/o/r/pulls/130/requested_reviewers"
        self.assertEqual(self.gh_posts(130), [f"{post} -f reviewers[]=alice -f reviewers[]=bob",
                                              f"{post} -f reviewers[]=alice"])
        self.assertEqual(self.state(130)["rerequested"], {"bob": "aaaaaaa1", "alice": "aaaaaaa2"})

    def test_a_failed_re_request_whose_pop_up_fails_goes_again_at_the_next_read(self):
        self.subscribe(132, 1)
        self.fx.gh_down = True
        self.fx.failing.add("--notify")
        self.observe(132, flags=(), rerequest=["alice"])
        self.assertNotIn("rerequested", self.state(132))
        self.fx.gh_down = False
        self.fx.failing.discard("--notify")
        self.observe(132, "c2", flags=(), rerequest=["alice"])
        self.assertEqual((len(self.gh_posts(132)), self.state(132)["rerequested"]), (2, {"alice": "aaaaaaa1"}))

    def test_a_failed_re_request_pops_up_once_and_is_not_retried_at_that_head(self):
        self.subscribe(131, 1)
        self.fx.gh_down = True
        self.observe(131, flags=(), rerequest=["alice"])
        tried = len(self.gh_posts(131))
        self.observe(131, "c2", flags=(), rerequest=["alice"])
        popups = self.popups(131)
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
        self.assertEqual(("due" in self.state(117), "due" in self.state(118)), (False, True))
        ended = self.state(117)["ended"]
        self.later(wakes.PRUNE_S - 1)
        self.assertEqual(self.state(117)["ended"], ended, "a day short of a week after its end")
        self.later(1)
        self.assertEqual(self.state(117), {})
        self.assertIn("subscribers", self.state(118))
        self.assertIn("due", self.state(118))

    def test_an_ended_pr_that_owes_an_ack_question_is_pruned_once_it_goes(self):
        # A week after its end, the ack question its session asked has not popped up yet: the PR stays until it does,
        # then goes with its send locks.
        self.subscribe(120, 1)
        self.observe(120, state="MERGED", flags=())
        self.put(120,lambda st: st.update(acks=[{"key": "k", "conv": conv(120, 1), "reason": "may I skip it?",
                                                  "ask": True, "popped": None, "at": wakes.iso(self.t)}]))
        self.fx.failing.add("--notify")
        self.later(wakes.PRUNE_S)
        self.assertEqual((len(self.popups(120)), self.state(120)["acks"][0]["popped"]), (1, None))
        self.fx.failing.discard("--notify")
        self.later(60)
        self.assertEqual((len(self.popups(120)), self.state(120), wakes.sends(URL.format(120)).exists()), (2, {}, False))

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

    def test_a_pr_reopened_after_an_end_whose_every_notice_went_unknown_wakes_again_for_the_same_state(self):
        # The unknown notice is retired and nobody is told, so the PR holds no end; the read that finds it open after
        # the closed one reopens it all the same, and forgets the wake it delivered.
        self.subscribe(162, 1)
        self.observe(162)
        self.fx.replies[conv(162, 1)] = "unknown"
        self.observe(162, "c2", state="CLOSED", flags=())
        del self.fx.replies[conv(162, 1)]
        self.assertEqual([k for k in wakes.ENDS if k in self.state(162)], [])
        self.observe(162, "c3")
        wakes_sent = [e for e in self.sends(162) if e.split(" ", 2)[2].startswith("WAKE ci-failed")]
        self.assertEqual([e.split()[1] for e in wakes_sent], ["a162/s1", "a162/s1"])


class BaseMovedTests(Wakes, unittest.TestCase):
    """A ready PR whose head cos verify passed on base while main moves on, its record and clone those of a real repo."""

    def setUp(self):
        super().setUp()
        self.repo = Moving(self.dir)
        self.sha = self.repo.head({"a.py": "mine", "b.py": "mine"})
        self.repo.verified(self.sha)

    def read(self, n, tip, sha=None, **more):
        """A pass on PR n's read, ready but for its base, main at tip; the state it stored."""
        self.run_pass({URL.format(n): pr_facts(n, **{"sha": sha or self.sha, "flags": (), "review": "APPROVED",
                                                     "base_sha": tip, **more})})
        return self.state(n)["last"]

    def test_its_lead_is_told_once_per_change_to_a_shared_file_until_a_head_verified_on_the_tip(self):
        self.subscribe(140, 1, via="push")
        self.assertTrue(self.read(140, self.repo.base)["ready"], "main where cos verify merged the head onto it")
        tip = self.repo.land({"a.py": "theirs", "c.py": "theirs"})
        s = self.read(140, tip)
        self.assertEqual((s["flags"], s["ready"], s["next"]), (["base-moved"], False, "lead fixing"))
        self.assertNotIn("ready", self.state(140))
        self.assertEqual(self.sends(140), [f"""send a140/s1 \
WAKE base-moved · {URL.format(140)} @ {self.sha[:7]}
base moved: main @ {tip[:7]} changed 1 file this PR changes since cos verify ran on {self.repo.base[:7]}: a.py
do: cos ack <url> "re-checking", then cos verify, which checks your head merged onto that tip; if it passes, end your \
turn with no push; if it fails, merge main in, fix, cos verify, push once.
{footer()[0]}"""])
        self.read(140, tip)
        self.read(140, self.repo.land({"c.py": "theirs again"}))
        self.assertEqual(len(self.sends(140)), 1, "a second pass, then a tip that changes no shared file further")
        tip = self.repo.land({"b.py": "theirs"})
        self.assertEqual(self.read(140, tip)["flags"], ["base-moved"])
        self.assertEqual(len(self.sends(140)), 2)
        self.assertIn("changed 2 files this PR changes since", self.sends(140)[1])
        self.repo.git(self.repo.clone, "fetch", "-q", "origin", tip)
        pushed = self.repo.head({"a.py": "both"}, parent=tip)
        self.repo.verified(pushed, base=tip, fork=tip)
        self.assertTrue(self.read(140, tip, sha=pushed)["ready"])
        self.assertEqual((len(self.sends(140)), self.state(140).get("pending")), (2, None))

    def test_a_change_to_a_shared_file_that_comes_back_after_a_recheck_wakes_again_and_one_told_of_does_not(self):
        self.subscribe(152, 1, via="push")
        for n, text in enumerate(("theirs", "1", "theirs"), 1):  # landed, reverted, landed again
            tip = self.repo.land({"a.py": text})
            self.read(152, tip)
            self.assertEqual(len(self.sends(152)), n, text)
            self.ack(152, 1)
            self.repo.verified(self.sha, base=tip)
            self.assertTrue(self.read(152, tip)["ready"])
        first = self.repo.land({"a.py": "more"})
        self.read(152, first)
        tip = self.repo.land({"b.py": "more"})
        self.read(152, tip)
        self.assertEqual(len(self.sends(152)), 5)
        self.repo.verified(self.sha, base=first)  # the re-check began before tip landed
        self.assertEqual(self.read(152, tip)["flags"], ["base-moved"])
        self.assertEqual(len(self.sends(152)), 5, "its lead was told of tip")

    def test_a_comment_answered_while_the_base_moved_is_handed_to_nobody(self):
        self.subscribe(153, 1, 2, via="push")
        tip = self.repo.land({"a.py": "theirs"})
        self.read(153, tip)
        self.ack(153, 1, "re-checking")
        self.read(153, tip, comments=[COMMENT])
        self.assertEqual(len(self.sends(153)), 2)
        self.assertEqual(self.read(153, tip)["flags"], ["base-moved"])
        self.later(1200)
        self.assertEqual(([s for _, s, _ in self.statuses(153)], len(self.sends(153))), (["active", "active"], 2))

    def test_a_missed_comment_answered_as_the_base_moves_is_not_replayed_while_that_wake_settles(self):
        self.subscribe(156, 1, via="push")
        self.live(156, 1, False)
        tip = self.repo.land({"a.py": "theirs"})
        self.read(156, self.repo.base, comments=[COMMENT])
        self.assertIn("pr-comments", self.state(156)["missed"]["key"])
        with mock.patch.object(prstate, "SETTLE_MAX_S", 600):
            self.read(156, tip)
            self.live(156, 1)
            self.assertEqual(self.session(156, 1, True), [])

    def test_a_base_moved_wake_is_handed_to_nobody_once_a_review_told_of_before_holds_again(self):
        self.subscribe(157, 1, 2, via="push")
        review = {"flags": ("changes-requested",), "review": "CHANGES_REQUESTED"}
        self.read(157, self.repo.base, **review)
        self.ack(157, 1)
        self.read(157, self.repo.land({"a.py": "theirs"}))
        self.assertEqual(len(self.sends(157)), 2)
        self.assertEqual(self.read(157, self.repo.base, **review)["flags"], ["changes-requested"])
        self.later(1200)
        self.assertEqual(([s for _, s, _ in self.statuses(157)], len(self.sends(157))), (["active", "active"], 2))

    def test_a_comment_answered_during_the_read_that_leaves_the_pr_ready_has_its_base_checked_at_once(self):
        self.subscribe(158, 1, via="push")
        self.read(158, self.repo.base, comments=[COMMENT])
        tip, logs = self.repo.land({"a.py": "theirs"}), wakes.logs

        def during(*args):
            self.ack(158, 1)
            return logs(*args)
        with mock.patch.object(wakes, "logs", during):
            s = self.read(158, tip, comments=[COMMENT])
        self.assertEqual((s["flags"], s["ready"], len(self.sends(158))), (["base-moved"], False, 2))

    def test_a_retargeted_pr_keeps_no_flag_in_a_live_read(self):
        self.subscribe(154, 1, via="push")
        tip = self.repo.land({"a.py": "theirs"})
        self.read(154, tip)
        facts = pr_facts(154, sha=self.sha, flags=(), review="APPROVED", base_sha=tip, base="feat/below")
        self.assertEqual(prstate.derive(facts, prstate.object_prior(self.state(154)), self.t)["flags"], [])

    def test_a_kinds_rule_drops_the_wake_and_the_pr_stays_not_ready(self):
        self.subscribe(155, 1, via="push")
        with wakes.write() as tx:
            tx.put(*rules.ROW, {"*": {"kinds": {"value": "-base-moved", "expires": None, "by": "shell", "at": "x"}}})
        s = self.read(155, self.repo.land({"a.py": "theirs"}))
        self.assertEqual((s["flags"], s["ready"], self.sends(155)), (["base-moved"], False, []))

    def test_a_recheck_that_passes_needs_no_push_and_hands_nothing_on_however_long_it_takes(self):
        for n, acked in ((141, True), (142, False)):  # without the ack the wake's line asks for first, it is handed on
            with self.subTest(acked=acked):
                self.subscribe(n, 1, 2, via="push")
                tip = self.repo.land({"a.py": f"theirs {n}"})
                self.read(n, tip)
                self.assertEqual(len(self.sends(n)), 1)
                if acked:
                    self.assertTrue(self.ack(n, 1, "re-checking")["acked"])
                self.later(601)  # past the ack delay, cos verify still at work
                self.assertEqual(self.read(n, tip)["flags"], ["base-moved"])
                self.assertEqual([e.split()[1] for e in self.sends(n)], [f"a{n}/s1"] if acked else [f"a{n}/s1", f"a{n}/s2"])
                self.repo.verified(self.sha, base=tip)
                self.assertTrue(self.read(n, tip)["ready"], "the same head, its record now on the tip")
                self.later(1200)
                if acked:
                    self.assertEqual((len(self.sends(n)), self.popups(n), self.state(n).get("missed")), (1, [], None))
                    self.assertEqual([s for _, s, _ in self.statuses(n)], ["active", "active"])
                self.repo.verified(self.sha)

    def test_a_pr_that_shares_no_path_or_has_no_rule_stays_ready_and_sends_nothing(self):
        tip = self.repo.land({"c.py": "theirs"})
        shared = self.repo.land({"a.py": "theirs"})
        r = self.repo.verified(self.sha)
        for n, why, to, record, base in (
                (143, "the new commits change no file of the PR", tip, r, "main"),
                (144, "no record", shared, None, "main"),
                (145, "a record with no clone, as an older cos wrote it", shared, {k: r[k] for k in r if k != "clone"}, "main"),
                (146, "a stacked PR", shared, r, "feat/below"),
                (147, "a record that failed, which cos queue stalls", shared, dict(r, verdict="fail"), "main")):
            with self.subTest(why):
                path = self.dir / "state/verify" / f"{self.sha}.json"
                path.write_text(json.dumps(record)) if record else path.unlink()
                self.subscribe(n, 1, via="push")
                s = self.read(n, to, base=base)
                self.assertEqual((s["flags"], s["ready"], self.sends(n)), ([], True, []))
                self.assertEqual((s.get("moved") or {}).get("why", ""), "")

    def test_a_pr_not_ready_otherwise_is_not_sent_back(self):
        self.subscribe(148, 1, via="push")
        tip = self.repo.land({"a.py": "theirs"})
        s = self.read(148, tip, review="REVIEW_REQUIRED")
        self.assertEqual((s["flags"], s["next"], self.sends(148)), ([], "waiting on review", []))
        self.assertEqual(self.read(148, tip)["flags"], ["base-moved"], "once approved")

    def test_a_watched_prs_human_hears_of_it_only_once_it_is_checked_again(self):
        self.subscribe(149, 1)
        tip = self.repo.land({"a.py": "theirs"})
        self.read(149, tip)
        self.assertEqual(self.popups(149), [])
        self.repo.verified(self.sha, base=tip)
        self.read(149, tip)
        self.assertEqual(len(self.popups(149)), 1)

    def test_a_check_that_could_not_run_leaves_the_pr_ready_and_is_tried_again_at_the_next_read(self):
        self.subscribe(150, 1, via="push")
        tip, away = self.repo.land({"a.py": "theirs"}), self.repo.origin.with_name("away")
        self.repo.origin.rename(away)
        s = self.read(150, tip)
        self.assertEqual((s["ready"], self.sends(150)), (True, []))
        self.assertIn("git fetch -q failed: fatal: ", s["moved"]["why"])
        away.rename(self.repo.origin)
        self.assertEqual(self.read(150, tip)["flags"], ["base-moved"])
        self.assertEqual(len(self.sends(150)), 1)

    def test_a_state_an_older_cos_stored_sends_nothing_until_a_read_finds_the_base_moved(self):
        self.subscribe(151, 1, via="push")
        tip = self.repo.land({"a.py": "theirs"})
        facts = pr_facts(151, sha=self.sha, flags=(), review="APPROVED", base_sha=tip)
        old = prstate.derive(facts, {}, self.t)
        self.assertNotIn("moved", old)
        self.put(151, lambda doc: doc.update(last=dict(old, read_at=wakes.iso(self.t)), due=self.t + 900))
        self.later(60)
        self.assertEqual(self.sends(151), [])
        self.assertTrue(prstate.derive(facts, prstate.object_prior(self.state(151)), self.t)["ready"])
        self.read(151, tip)
        self.assertEqual(len(self.sends(151)), 1)
        s = prstate.derive(facts, prstate.object_prior(self.state(151)), self.t)  # as cos pr and cos board --live read it
        self.assertEqual(s["flags"], ["base-moved"])
        self.assertIn("\nstate: base-moved", prstate.show(s, None))


class BackoffTests(Wakes, unittest.TestCase):
    """A target that cannot be reached gets the same wake again at a doubling delay from the hot delay (60 here)."""
    POLL_S = "3600"

    def unread(self, n, k):
        self.fx.replies[conv(n, k)] = "unknown"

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
        self.assertEqual(self.backoff(501, 1), {"n": 1, "until": self.t + 60})
        self.due_now(501, 1)
        self.observe(501, "c6")
        self.observe(501, "c7")
        self.assertEqual(len(self.deliveries(501)), 2)
        self.assertEqual(self.backoff(501, 1), {"n": 2, "until": self.t + 120})
        self.due_now(501, 1, n=9)
        self.observe(501, "c8")
        self.assertEqual(self.backoff(501, 1)["until"], self.t + 3600)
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
        self.unread(503, 1)
        self.observe(503)
        self.assertIsNotNone(self.backoff(503, 1))
        del self.fx.replies[conv(503, 1)]
        self.session(503, 1, True, pane="block:503-1", cwd="/w/503/1")
        self.assertIsNone(self.backoff(503, 1))
        self.observe(503, "c2")
        self.assertEqual(len(self.deliveries(503)), 2)
        self.assertEqual(self.state(503)["owner"], conv(503, 1))

    def test_the_backoff_resets_on_a_push(self):
        self.subscribe(504, 1)
        self.unread(504, 1)
        self.observe(504)
        del self.fx.replies[conv(504, 1)]
        self.call_subscribe(504, sub(504, 1, push={"sha": "aaaaaaa1", "at": 9}))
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
        self.unread(507, 2)
        self.observe(507)
        self.assertEqual([r["request"]["conv"] for r in self.deliveries(507)], [conv(507, 1), conv(507, 2)])
        del self.fx.replies[conv(507, 2)]
        self.session(507, 2, True, pane="block:507-2", cwd="/w/507/2")
        self.observe(507, "c2")
        self.assertEqual([r["request"]["conv"] for r in self.deliveries(507)], [conv(507, 1), conv(507, 2), conv(507, 2)])
        self.assertEqual(self.state(507)["owner"], conv(507, 2))

    def test_a_handoff_skips_a_failed_target_still_backed_off(self):
        self.subscribe(508, 1, 2)
        self.live(508, 1, live=False)
        self.live(508, 2, live=False)
        self.observe(508)
        self.call_subscribe(508, sub(508, 1, via="push", push={"sha": "aaaaaaa1", "at": 9}))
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
        self.fx.failing.add("--notify")
        self.observe(510)
        self.assertNotIn("notified", self.state(510))
        self.fx.failing.discard("--notify")
        self.observe(510, "c2")
        self.assertEqual((len(self.deliveries(510)), len(self.popups(510))), (1, 2))
        self.assertEqual(self.state(510)["notified"], {"aaaaaaa1": True})

    def test_a_pass_tries_a_failing_pop_up_once(self):
        self.subscribe(511, 1)
        self.live(511, 1, live=False)
        self.fx.failing.add("--notify")
        self.observe(511)
        self.assertEqual(len(self.popups(511)), 1)
        self.run_pass()
        self.assertEqual(len(self.popups(511)), 2, "a pass with no read tries it once, in its first drain alone")

    def test_a_long_run_of_misses_stays_at_the_cap(self):
        self.subscribe(512, 1)
        self.live(512, 1, live=False)
        self.observe(512)
        self.due_now(512, 1, n=2000)
        self.observe(512, "c2")
        self.assertEqual(self.backoff(512, 1), {"n": 2001, "until": self.t + 3600})

    def test_a_failover_reaches_an_unread_target_still_backed_off(self):
        self.subscribe(513, 1, 2)
        s = self.observe(513)
        self.put(513, lambda st: st.update(backoff={"key": s["wake_key"], "to": {conv(513, 2): {"n": 3, "until": 2e9}}}))
        self.session(513, 1, False)
        self.assertEqual([r["request"]["conv"] for r in self.deliveries(513)], [conv(513, 1), conv(513, 2)])
        self.assertEqual(self.state(513)["owner"], conv(513, 2))

    def test_the_backoff_resets_on_an_ack(self):
        self.subscribe(506, 1)
        s = self.observe(506)
        self.put(506, lambda st: st.update(backoff={"key": s["wake_key"], "to": {conv(506, 1): {"n": 3, "until": 0}}}))
        self.assertTrue(self.ack(506, 1)["acked"])
        self.assertNotIn("backoff", self.state(506))


class BackoffFailoverTests(Wakes, unittest.TestCase):
    ACK_S, POLL_S = "1", "3600"
    backoff = BackoffTests.backoff

    def test_a_backed_off_target_still_gets_the_failover_and_the_human_the_pop_up_at_the_ack_timeout(self):
        self.subscribe(511, 1, 2)
        self.live(511, 1, live=False)
        s = self.observe(511)
        self.assertEqual([(r["request"]["conv"], r["reply"]["result"]) for r in self.deliveries(511)],
                         [(conv(511, 1), "failed"), (conv(511, 2), "delivered")])
        self.assertEqual(self.backoff(511, 1)["n"], 1)
        self.later(1)
        self.assertEqual([r["request"]["conv"] for r in self.deliveries(511)], [conv(511, 1), conv(511, 2)])
        self.assertEqual(self.statuses(511), [("1", "offline", "deliver failed: no transcript here"), ("2", "offline", "no ack")])
        self.assertEqual((self.state(511)["missed"]["key"], len(self.popups(511))), (s["wake_key"], 1))


class AckTests(Wakes, unittest.TestCase):
    ACK_S = "1"

    def test_an_unacked_wake_fails_over_after_the_timeout(self):
        self.subscribe(105, 1, 2)
        s = self.observe(105)
        self.later(1)
        got = self.sends(105)
        self.assertEqual([e.split()[1] for e in got], ["a105/s1", "a105/s2"])
        self.assertEqual(after_do(got[1]), footer())
        st = self.state(105)
        self.assertEqual(self.statuses(105), [("1", "offline", "no ack"), ("2", "active", None)])
        self.assertEqual((st["owner"], st["pending"]["to"], st["pending"]["key"], st["delivered"][s["wake_key"]]),
                         (conv(105, 2), conv(105, 2), s["wake_key"], conv(105, 2)))
        self.observe(105, "c2")
        self.assertEqual(len(self.sends(105)), 2)

    def test_a_who_failure_during_failover_retries_instead_of_losing_the_wake(self):
        self.subscribe(122, 1, 2)
        self.observe(122)
        self.fx.down = True
        self.later(1)
        st = self.state(122)
        self.assertEqual((len(self.sends(122)), st["pending"]["to"], st["pending"]["phase"]), (1, conv(122, 2), "retry"))
        self.assertEqual(self.statuses(122), [("1", "offline", "no ack"), ("2", "active", None)])
        self.fx.down = False
        self.later(1)
        self.assertEqual(self.state(122)["owner"], conv(122, 2))
        self.assertEqual(len(self.sends(122)), 2)

    def test_the_owner_pushing_acks_and_another_subscriber_does_not(self):
        self.subscribe(108, 1, 2)
        self.observe(108)
        self.call_subscribe(108, sub(108, 2, push={"sha": "c1", "at": 5}))
        self.assertIn("pending", self.state(108))
        self.call_subscribe(108, sub(108, 1, push={"sha": "c2", "at": 6}))
        self.assertNotIn("pending", self.state(108))
        self.later(1)
        self.assertEqual(len(self.sends(108)), 1)
        self.assertEqual(self.statuses(108), [("1", "active", None), ("2", "active", None)])

    def test_a_push_while_the_wake_is_still_offered_does_not_ack_it(self):
        self.subscribe(507, 1)
        self.observe(507)
        self.put(507, lambda st: st["pending"].update(phase="offered"))
        wakes.subscribe(URL.format(507), sub(507, 1, push={"sha": "c1", "at": int(self.t) + 1}), now=self.t)
        self.assertEqual(self.state(507)["pending"]["phase"], "offered")

    def test_a_declined_owner_stays_declined_when_its_timeout_fires(self):
        self.subscribe(120, 1, 2)
        self.observe(120)
        self.decline(120, 1)
        self.later(1)
        self.assertEqual(self.state(120)["owner"], conv(120, 2))
        self.assertEqual(len(self.sends(120)), 2)
        self.assertEqual(self.statuses(120), [("1", "declined", None), ("2", "active", None)])

    def test_nobody_left_sets_missed_and_pops_up_once_per_head(self):
        self.subscribe(109, 1, push={"sha": "aaaaaaa1", "at": 5})
        s = self.observe(109)
        self.later(1)
        st = self.state(109)
        self.assertEqual(self.statuses(109), [("1", "offline", "no ack")])
        self.assertEqual((st["missed"]["key"], st["notified"], "owner" in st, "pending" in st),
                         (s["wake_key"], {"aaaaaaa1": True}, False, False))
        [pop] = self.popups(109)
        self.assertIn("cd /w/109/1 && claude --resume c109-1", pop)
        other = self.observe(109, "c2", sha="aaaaaaa1", flags=("ci-failed", "conflict"))
        self.later(1)
        self.assertEqual(self.state(109)["missed"]["key"], other["wake_key"])
        self.assertEqual(len(self.popups(109)), 1)
        self.assertEqual(len([e for e in self.sends(109) if e.startswith("send a109")]), 2, "a new key reaches it")
        self.observe(109, "c3", sha="ccccccc3")
        self.later(1)
        self.assertEqual(len(self.popups(109)), 2)
        self.assertEqual(set(self.state(109)["notified"]), {"aaaaaaa1", "ccccccc3"})

    def test_a_pr_that_turns_healthy_before_the_timeout_does_not_fail_over(self):
        self.subscribe(125, 1, 2)
        self.observe(125)
        self.observe(125, "c2", flags=())
        self.assertNotIn("pending", self.state(125))
        self.later(1)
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
                self.later(1)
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
        for _ in ks:
            self.later(1)
        self.assertIn("missed", self.state(n))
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
        self.assertEqual(len(self.woken(170)), 2)
        self.assertEqual(self.state(170)["delivered"].get(new["wake_key"]), conv(170, 1))

    def test_a_no_ack_subscriber_is_offered_the_next_wake_key(self):
        self.missed(175, 1)
        self.assertEqual(self.statuses(175), [("1", "offline", "no ack")])
        self.observe(175, "c2")
        self.assertEqual(len(self.woken(175)), 1, "the wake it did not ack is not offered again")
        new = self.observe(175, "c3", sha="bbbbbbb2")
        self.assertEqual(len(self.woken(175)), 2)
        self.assertTrue(self.woken(175)[1].startswith(f"send a175/s1 WAKE ci-failed · {URL.format(175)} @ bbbbbbb"))
        self.assertEqual(self.state(175)["delivered"].get(new["wake_key"]), conv(175, 1))

    def push(self, n, k, sha, branch=True):
        """k pushes sha now: the subscribe a branch's push forwards (branch), else the one a promotion carries."""
        self.live(n, k)
        self.call_subscribe(n, sub(n, k, push={"sha": sha, "at": int(self.t)}), branch=branch)

    def test_a_push_of_another_head_by_the_session_the_missed_wake_went_to_answers_it(self):
        s = self.missed(176, 1)
        self.push(176, 1, "bbbbbbb2")
        st = self.state(176)
        self.assertEqual((len(self.woken(176)), "missed" in st, st.get("owner"), self.statuses(176)),
                         (1, False, conv(176, 1), [("1", "active", None)]),
                         "the missed wake is not offered again, and the pusher owns the PR")
        self.assertEqual(st["delivered"], {s["wake_key"]: conv(176, 1)})
        new = self.observe(176, "c2", sha="bbbbbbb2")
        self.assertEqual(len(self.woken(176)), 2)
        self.assertTrue(self.woken(176)[1].startswith(f"send a176/s1 WAKE ci-failed · {URL.format(176)} @ bbbbbbb"))
        self.assertEqual(self.state(176)["delivered"].get(new["wake_key"]), conv(176, 1))

    def test_a_push_answers_the_missed_wake_while_another_keys_offer_waits_on_its_report(self):
        self.missed(177, 1)
        seen = {}

        def pushes(r):  # the push lands while the other key's offer is out
            if "review-threads" in r.get("packet", "") and not seen:
                wakes.subscribe(URL.format(177), sub(177, 1, push={"sha": "bbbbbbb2", "at": int(self.t)}), branch=True,
                                now=self.t)
                seen.update(self.state(177))
        self.fx.during = pushes
        self.observe(177, "c2", flags=("ci-failed", "review-threads"), threads=[THREAD])
        self.assertEqual((seen["pending"]["phase"], "missed" in seen, seen.get("owner")),
                         ("offered", False, conv(177, 1)))
        self.assertEqual([e.split(" · ")[0] for e in self.woken(177)],
                         ["send a177/s1 WAKE ci-failed", "send a177/s1 WAKE ci-failed+review-threads"])

    def test_a_push_of_another_head_by_a_session_the_missed_wake_never_went_to_answers_it_and_hurries_the_read(self):
        s = self.missed(178, 1)
        self.put(178, lambda st: st.update(due=self.t + 330))  # the PR's next read, a cold poll away
        self.push(178, 2, "bbbbbbb2")
        st = self.state(178)
        self.assertEqual((len(self.woken(178)), "missed" in st, "pending" in st, st["due"], st.get("owner")),
                         (1, False, False, self.t, conv(178, 2)),
                         "the pusher is sent nothing of the old head and owns the PR, which is read again now")
        self.assertEqual(st["delivered"], {s["wake_key"]: conv(178, 1)})
        new = self.observe(178, "c2", sha="bbbbbbb2")  # s1, first in line, can still be reached: the owner comes first
        self.assertEqual([e.split("\n")[0] for e in self.woken(178)],
                         [f"send a178/s1 WAKE ci-failed · {URL.format(178)} @ aaaaaaa",
                          f"send a178/s2 WAKE ci-failed · {URL.format(178)} @ bbbbbbb"])
        self.assertEqual(self.state(178)["delivered"].get(new["wake_key"]), conv(178, 2))

    def test_a_declined_sessions_push_of_another_head_answers_the_missed_wake_and_owns_nothing(self):
        self.subscribe(184, 1, 2)
        self.decline(184, 2)
        self.observe(184)
        self.later(1)  # s1 acks nothing and the declined s2 is offered nothing: missed
        self.assertIn("missed", self.state(184))
        self.push(184, 2, "bbbbbbb2")
        st = self.state(184)
        self.assertEqual(("missed" in st, "owner" in st, self.statuses(184)[1][:2]), (False, False, ("2", "declined")))

    def test_a_push_of_the_missed_wakes_own_head_gets_the_missed_packet_whoever_pushes(self):
        for n, k in ((179, 1), (180, 2)):
            with self.subTest(k=k):
                self.missed(n, 1)
                self.push(n, k, "aaaaaaa1")
                self.assertEqual([e.split("\n")[0] for e in self.woken(n)],
                                 [f"send a{n}/s1 WAKE ci-failed · {URL.format(n)} @ aaaaaaa",
                                  f"send a{n}/s{k} WAKE ci-failed · {URL.format(n)} @ aaaaaaa"])

    def test_a_push_branch_promote_carries_leaves_the_missed_wake_to_its_session(self):
        # A promotion carries each push its branch kept, which may predate the wake.
        self.missed(182, 1)
        self.push(182, 1, "bbbbbbb2", branch=False)
        self.assertEqual([e.split(" · ")[0] for e in self.woken(182)], ["send a182/s1 WAKE ci-failed"] * 2)

    def test_a_push_that_answers_the_missed_wake_retires_its_offer_to_another_subscriber(self):
        self.missed(183, 1)
        self.fx.failing.add("a183/s2")
        self.live(183, 2)

        def pushes(r):  # s1's push lands while the missed wake's offer to s2 is out, and that offer then fails
            if r["conv"] == conv(183, 2):
                self.fx.during = None
                wakes.subscribe(URL.format(183), sub(183, 1, push={"sha": "bbbbbbb2", "at": int(self.t)}), branch=True,
                                now=self.t)
        self.fx.during = pushes
        self.call_subscribe(183, sub(183, 2))
        st = self.state(183)
        self.assertEqual(([e.split(" · ")[0] for e in self.woken(183)], "pending" in st, "missed" in st, st.get("owner")),
                         (["send a183/s1 WAKE ci-failed", "send a183/s2 WAKE ci-failed"], False, False, conv(183, 1)),
                         "the failed offer's answer hands the answered wake to nobody, and the pusher owns the PR")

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
        self.put(172, lambda st: st["subscribers"].append(dict(st["subscribers"][0], conv=conv(172, 2), status="active",
                                                               offline=None)))
        self.missed(173, 1)
        self.decline(173, 1)
        self.missed(174, 1)
        self.observe(174, "c2", flags=())
        self.assertNotIn("missed", self.state(174))
        for n, k in ((172, 2), (172, 9), (173, 1), (174, 1)):
            with self.subTest(n=n, k=k):
                before = self.state(n)
                self.assertEqual(self.ack(n, k), {"acked": False})
                self.assertEqual(self.state(n), before)


class PRAckTests(Wakes, unittest.TestCase):
    """cos ack: a session answers the wake it holds with no push."""

    def test_only_the_session_that_holds_the_delivered_wake_acks_it(self):
        self.subscribe(150, 1, 2)
        self.observe(150)
        before = self.state(150)
        for k in (2, 9):
            self.assertEqual(self.ack(150, k), {"acked": False}, "another subscriber, a stranger")
        self.assertEqual(self.state(150), before)
        self.subscribe(151, 1)
        self.observe(151)
        self.decline(151, 1)
        before = self.state(151)
        self.assertEqual(before["pending"]["to"], conv(151, 1), "decline leaves the pending wake")
        self.assertNotIn("owner", before, "and gives up the PR")
        self.assertEqual(self.ack(151, 1), {"acked": False})
        self.assertEqual(self.state(151), before)

    def test_a_wake_still_offered_is_not_acked(self):
        self.subscribe(152, 1)
        self.observe(152)
        self.put(152, lambda st: st["pending"].update(phase="offered"))
        before = self.state(152)
        self.assertEqual(self.ack(152, 1), {"acked": False})
        self.assertEqual(self.state(152), before)

    def test_a_repeated_ack_is_one_row(self):
        self.subscribe(153, 1)
        s = self.observe(153)
        self.assertEqual(self.ack(153, 1), {"acked": True, "key": s["wake_key"], "popped": None})
        self.assertEqual(self.ack(153, 1), {"acked": False}, "the second finds the wake answered")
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
        self.fx.failing.add("--notify")
        self.assertEqual(self.ack(155, 1, question, ask=True), {"acked": True, "key": s["wake_key"], "popped": False})
        st = self.state(155)
        self.assertEqual(("pending" in st, st["acks"][0]["popped"]), (False, False), "the ack holds without its pop-up")
        self.assertEqual(len(self.popups(155)), 1)

    def test_an_ack_whose_pop_up_goes_unrecorded_says_so_apart_from_the_ack_and_the_pop_up(self):
        self.subscribe(157, 1)
        s = self.observe(157)
        locked = wakes.Error(f"{wakes.db_path()}: database is locked")
        with mock.patch.object(wakes, "marked", side_effect=locked):
            got = self.ack(157, 1, "may I skip it?", ask=True)
        self.assertEqual(got, {"acked": True, "key": s["wake_key"], "popped": True, "unmarked": str(locked)})
        st = self.state(157)
        self.assertEqual((len(self.popups(157)), "pending" in st, st["acks"][-1]["popped"]), (1, False, None))

    def test_a_pass_while_cos_ack_still_pops_its_question_up_past_the_10_minutes_pops_up_none(self):
        self.subscribe(159, 1)
        self.observe(159)
        popup, passed = self.fx.popup, []

        def slow(text):
            if not passed:
                passed.append(self.t)
                self.later(wakes.CLAIM_S + 60)
            return popup(text)
        self.fx.popup = slow
        self.assertEqual(self.ack(159, 1, "may I skip it?", ask=True)["popped"], True)
        self.assertEqual((len(self.popups(159)), len(passed), self.state(159)["acks"][-1]["popped"]), (1, 1, True))

    def test_an_ack_whose_row_a_pass_popped_up_and_later_acks_pushed_out_reports_it_popped(self):
        # cos ack stalls past the 10 minutes before it holds its row's send lock: a pass pops the question up, and 20
        # later acks push the settled row out; only a pop-up that went settles it, so the human got the question.
        self.subscribe(160, 1)
        self.observe(160)
        sending, stalled = wakes.sending, []

        def stalls(url, rows, row, wait=True):
            if not stalled:
                stalled.append(row)
                self.later(wakes.CLAIM_S)
                self.put(160, lambda st: st.update(acks=wakes.kept(
                    [*st["acks"], *(dict(row, key=f"k{i}", ask=False) for i in range(wakes.KEPT))])))
            return sending(url, rows, row, wait)
        with mock.patch.object(wakes, "sending", stalls):
            got = self.ack(160, 1, "may I skip it?", ask=True)
        self.assertEqual((got["popped"], len(self.popups(160)), len(self.state(160)["acks"])), (True, 1, wakes.KEPT))

    def test_an_ack_question_left_unshown_is_kept_past_the_last_20_acks_until_it_goes(self):
        self.subscribe(158, 1)
        s = self.observe(158)
        row = {"conv": conv(158, 1), "popped": None, "at": wakes.iso(self.t)}
        self.put(158, lambda st: st.update(acks=[dict(row, key="k0", reason="may I skip it?", ask=True),
                                                 *(dict(row, key=f"k{i}", reason="done", ask=False)
                                                   for i in range(1, wakes.KEPT + 1))]))
        self.assertEqual(self.ack(158, 1)["key"], s["wake_key"])
        acks = self.state(158)["acks"]
        self.assertEqual([a["key"] for a in acks], ["k0", *(f"k{i}" for i in range(2, wakes.KEPT + 1)), s["wake_key"]],
                         "the last 20 and the older one still owed")
        self.later(600)
        [pop] = self.popups(158)
        self.assertIn("a158/s1 asks you: may I skip it?", pop)

    def test_a_bad_ack_raises_and_writes_nothing(self):
        self.subscribe(156, 1)
        self.observe(156)
        before = self.state(156)
        good = {"c": conv(156, 1), "reason": "nothing to push", "ask": False}
        for bad in (dict(good, c="nope"), dict(good, reason=""), dict(good, reason=" \n"), dict(good, reason=7),
                    dict(good, ask="yes")):
            with self.subTest(arg=bad), self.assertRaises(ValueError):
                wakes.ack(URL.format(156), bad["c"], bad["reason"], bad["ask"], fx=self.fx, now=self.t)
        self.assertEqual(self.state(156), before)


class SessionTests(Wakes, unittest.TestCase):
    ACK_S = "60"

    def test_an_ending_owner_hands_its_pending_wake_to_the_next_subscriber_at_once(self):
        self.subscribe(201, 1, 2)
        s = self.observe(201)
        armed = self.state(201)["pending"]
        self.t += 10
        self.assertEqual(self.session(201, 1, False), [])
        self.assertEqual([e.split()[1] for e in self.sends(201)], ["a201/s1", "a201/s2"])
        self.assertEqual(self.statuses(201), [("1", "offline", "session ended"), ("2", "active", None)])
        st = self.state(201)
        self.assertEqual((st["owner"], st["pending"]["to"], st["delivered"][s["wake_key"]]),
                         (conv(201, 2), conv(201, 2), conv(201, 2)))
        self.t = armed["due"]
        self.run_pass()
        self.assertEqual(self.state(201), st, "the first delivery's deadline does nothing")
        self.assertEqual(self.session(201, 1, False), [])
        self.assertEqual((self.state(201), len(self.sends(201))), (st, 2))

    def test_an_ending_subscriber_that_is_not_the_owner_leaves_the_owner_its_wake(self):
        self.subscribe(202, 1, 2)
        self.observe(202)
        before = self.state(202)
        self.session(202, 2, False)
        self.assertEqual(self.statuses(202), [("1", "active", None), ("2", "offline", "session ended")])
        st = self.state(202)
        self.assertEqual((st["owner"], st["pending"], len(self.sends(202))), (conv(202, 1), before["pending"], 1))

    def test_an_ending_owner_with_no_wake_pending_gives_up_the_pr(self):
        self.subscribe(208, 1, 2)
        self.observe(208)
        self.call_subscribe(208, sub(208, 1, push={"sha": "c1", "at": int(self.t)}))
        self.session(208, 1, False)
        st = self.state(208)
        self.assertEqual(("owner" in st, "pending" in st, len(self.sends(208))), (False, False, 1))

    def test_an_ended_session_seen_live_at_the_next_wake_is_revived(self):
        self.subscribe(209, 1)
        self.session(209, 1, False)
        self.observe(209)
        self.assertEqual(self.statuses(209), [("1", "active", None)])
        self.assertEqual([e.split()[1] for e in self.sends(209)], ["a209/s1"])

    def test_a_resumed_session_takes_the_wake_it_missed_without_a_reason_send(self):
        self.subscribe(203, 1)
        s = self.observe(203)
        armed = self.state(203)["pending"]
        self.session(203, 1, False)
        self.assertEqual(self.state(203)["missed"]["key"], s["wake_key"])
        sent = self.sends(203)
        self.t += 10
        [(url, packet)] = self.session(203, 1, True)
        self.assertEqual((url, self.sends(203)), (URL.format(203), sent))
        lines = packet.split("\n")
        self.assertTrue(lines[0].startswith(f"WAKE ci-failed · {URL.format(203)} @ aaaaaaa"), lines[0])
        self.assertEqual(after_do(packet), footer())
        st = self.state(203)
        self.assertEqual(self.statuses(203), [("1", "active", None)])
        self.assertEqual((st["owner"], st["delivered"][s["wake_key"]], st["pending"]["to"], "missed" in st),
                         (conv(203, 1), conv(203, 1), conv(203, 1), False))
        self.assertEqual(self.mine(203, 1)["wake"]["key"], s["wake_key"], "its session record holds the printed wake")
        self.assertEqual(st["pending"]["due"], self.t + 60, "the resumed assignment arms its own deadline")
        self.assertEqual(self.session(203, 1, True), [])
        self.t = armed["due"]
        self.run_pass()
        self.assertEqual(self.state(203), st)
        self.t = st["pending"]["due"]
        self.run_pass()
        self.assertEqual(self.statuses(203), [("1", "offline", "no ack")])
        self.assertEqual(self.state(203)["missed"]["key"], s["wake_key"])

    def test_a_resume_stopped_after_its_first_packet_leaves_the_next_for_the_next_resume(self):
        # One session on two PRs, gone when each wake came: its hook prints the first packet and is killed.
        for n in (232, 233):
            self.call_subscribe(n, sub(232, 1))
            self.observe(n)
        urls = sorted(URL.format(n) for n in (232, 233))
        self.assertEqual([("missed" in self.state(n), self.statuses(n)[0][1]) for n in (232, 233)],
                         [(True, "offline")] * 2)
        first = next(iter(wakes.session(conv(232, 1), True, now=self.t)))
        rest = list(wakes.session(conv(232, 1), True, now=self.t))
        self.assertEqual([first[0], *(url for url, _ in rest)], urls)
        self.assertTrue(rest[0][1].startswith(f"WAKE ci-failed · {URL.format(233)} @ aaaaaaa"), rest[0][1])

    def test_a_session_that_died_holding_a_wake_unacked_gets_it_again_when_resumed(self):
        self.subscribe(231, 1)
        s = self.observe(231)
        armed = self.state(231)["pending"]
        self.assertEqual((armed["to"], armed["phase"]), (conv(231, 1), "delivered"))
        # Killed before it acked (a reboot sends no SessionEnd that lands): the PR still sees it holding the wake.
        self.t += 10
        [(_, packet)] = self.session(231, 1, True, pane="block:new", cwd="/w/231/1")
        lines = packet.split("\n")
        self.assertTrue(lines[0].startswith(f"WAKE ci-failed · {URL.format(231)} @ aaaaaaa"), lines[0])
        self.assertEqual(after_do(packet), footer())
        self.assertEqual(len(self.sends(231)), 1, "the hook prints it: no Reason send")
        st = self.state(231)
        self.assertEqual((st["owner"], st["pending"]["to"], st["pending"]["phase"], st["delivered"][s["wake_key"]]),
                         (conv(231, 1), conv(231, 1), "delivered", conv(231, 1)))
        self.assertNotEqual(st["pending"]["gen"], armed["gen"])
        self.assertEqual(st["pending"]["due"], self.t + 60, "the new delivery arms its own deadline")
        # The same start's second hook (a chief's own settings carry it beside its --settings) prints nothing more.
        self.assertEqual(self.session(231, 1, True, pane="block:new", cwd="/w/231/1"), [])
        self.t = armed["due"]
        self.run_pass()
        self.assertEqual(self.state(231), st, "the first delivery's deadline does nothing")
        self.assertEqual(self.ack(231, 1), {"acked": True, "key": s["wake_key"], "popped": None})
        self.t = st["pending"]["due"]
        self.run_pass()
        st = self.state(231)
        self.assertEqual((st["owner"], "pending" in st, "missed" in st, self.statuses(231)),
                         (conv(231, 1), False, False, [("1", "active", None)]), "acked: its deadline does nothing")

    def test_a_resumed_session_records_its_new_pane_and_its_next_wake_goes_there(self):
        self.subscribe(216, 1)
        self.assertEqual(self.session(216, 1, True, pane="block:new", cwd="/w/216/new"), [])
        entry = self.state(216)["subscribers"][0]
        self.assertEqual((entry["pane"], entry["cwd"]), ("block:new", "/w/216/new"))
        self.call_subscribe(216, sub(216, 1, pane="", cwd=""))  # cos watch run outside the session reads no pane
        self.observe(216)
        [got] = self.deliveries(216)
        self.assertEqual((got["request"]["pane"], got["request"]["cwd"]), ("block:new", "/w/216/new"))

    def test_a_resume_leaves_a_live_owner_its_pr(self):
        self.subscribe(204, 1, 2)
        self.observe(204)
        self.session(204, 2, False)
        self.assertEqual(self.session(204, 2, True, pane="block:204-2", cwd="/w/204/2"), [])
        self.assertEqual(self.statuses(204), [("1", "active", None), ("2", "active", None)])
        self.assertEqual((self.state(204)["owner"], len(self.sends(204))), (conv(204, 1), 1))

    def test_a_resume_leaves_a_missed_wake_to_the_session_that_took_the_pr(self):
        self.subscribe(205, 1)
        self.live(205, 1, live=False)
        self.observe(205)
        self.fx.down = True
        self.live(205, 2)
        self.call_subscribe(205, sub(205, 2), take=True)
        self.fx.down = False
        self.assertEqual(self.session(205, 1, True, pane="block:205-1", cwd="/w/205/1"), [])
        st = self.state(205)
        self.assertEqual((st["owner"], "missed" in st), (conv(205, 2), True))

    def test_a_declined_subscriber_ending_or_resuming_changes_nothing(self):
        self.subscribe(206, 1, 2)
        self.decline(206, 2)
        self.live(206, 1, live=False)
        self.observe(206)
        before = self.state(206)
        self.assertIn("missed", before)
        for live in (False, True):
            self.assertEqual(self.session(206, 2, live), [])
        self.assertEqual(self.session(206, 9, True), [])
        self.assertEqual(self.state(206), before)
        self.assertEqual([e.split()[1] for e in self.sends(206)], ["--notify"], "the declined session gets no wake")
        self.call_subscribe(206, sub(206, 2, address="a206/new"))
        self.assertEqual((self.statuses(206)[1], self.state(206)["subscribers"][1]["address"]),
                         (("2", "declined", None), "a206/new"), "declined until a take, its address updated")

    def test_a_malformed_session_call_raises(self):
        for c, live in (("nope", True), (conv(207, 1), "yes"), (conv(207, 1), None)):
            with self.subTest(conv=c, live=live), self.assertRaises(ValueError):
                list(wakes.session(c, live, now=self.t))
        self.assertEqual(self.state(207), {})

    def test_a_take_supersedes_an_offer_still_waiting_on_its_report(self):
        self.subscribe(292, 1, 2)
        s, seen = pr_state(292), {}

        def takes(r):  # the take lands while the offer to s1 is out
            if r["conv"] == conv(292, 1):
                self.fx.during = None
                seen.update(self.state(292))
                wakes.subscribe(URL.format(292), sub(292, 2), take=True, now=self.t)
        self.fx.during = takes
        self.observe(292)
        self.assertEqual(seen["pending"]["phase"], "offered")
        st = self.state(292)
        self.assertEqual((st["owner"], st["delivered"][s["wake_key"]], st["pending"]["to"]), (conv(292, 2),) * 3,
                         "the first offer's late delivered answer changes nothing")
        self.assertEqual([e.split()[1] for e in self.sends(292)], ["a292/s1", "a292/s2"])

    def test_a_late_report_for_an_older_offer_changes_nothing(self):
        self.subscribe(210, 1, 2)
        s = self.observe(210)
        st = self.state(210)
        self.assertEqual((st["owner"], st["pending"]["phase"]), (conv(210, 1), "delivered"))
        base = {"who": conv(210, 1), "key": s["wake_key"], "gen": st["pending"]["gen"]}
        for late in ({"gen": "an-older-offer", "result": "failed"}, {"result": "failed"},
                     {"who": conv(210, 2), "result": "delivered"}, {"key": "bbbbbbb2/ci-failed/", "result": "delivered"}):
            a = dict(base, **late)
            with wakes.write() as tx:
                doc = tx.get("PR", URL.format(210))
                wakes.report(doc, a["who"], a["key"], a["gen"], a["result"], "why", False, self.t)
                tx.put("PR", URL.format(210), doc)
            self.run_pass()
        self.assertEqual((self.state(210), len(self.sends(210))), (st, 1))

    def test_a_session_owner_holding_two_prs_keeps_each_prs_wake_and_marks_apart(self):
        chief = {"conv": "claude-code:chief", "address": "a/chief", "worktree": "/w/chief", "via": "push"}
        self.fx.live["claude-code:chief"] = "a/chief"
        for n in (211, 212):
            self.call_subscribe(n, chief)
        a = self.observe(211)
        b = self.observe(212, flags=("review-threads",), threads=[THREAD], rerequest=["alice"])
        records = {n: self.state(n)["sessions"]["claude-code:chief"] for n in (211, 212)}
        self.assertEqual({n: e["wake"]["key"] for n, e in records.items()}, {211: a["wake_key"], 212: b["wake_key"]})
        self.assertEqual([(self.state(n).get("rerequested"), "ci" in records[n]) for n in (211, 212)],
                         [(None, True), ({"alice": b["sha"]}, False)])
        self.assertEqual([e.split()[1] for e in self.sends(211) + self.sends(212)], ["a/chief", "a/chief"])
        for n, left in ((211, 212), (212, None)):
            for cycle in ("c2", "c3"):  # the second read, its notice told since the first, takes it out of the poll set
                self.observe(n, cycle, state="MERGED", flags=())
            self.later(wakes.PRUNE_S)
            self.assertEqual(self.state(n), {})
            if left:
                self.assertIn("claude-code:chief", self.state(left)["sessions"], "the other PR keeps its record")

    def test_a_session_packet_carries_its_ci_round_from_2(self):
        self.subscribe(213, 1)
        for n in (1, 2, 3):
            self.observe(213, f"c{n}", sha=f"aaaaaaa{n}")
        self.observe(213, "c4", sha="aaaaaaa4", flags=(), checks={"rollup": "SUCCESS", "failed": []})
        self.observe(213, "c5", sha="aaaaaaa5")
        got = [e for e in self.sends(213) if not e.startswith("send --notify")]
        self.assertEqual([e.split("\n")[1].split(":")[0] for e in got], ["failed", "round 2", "round 3", "failed"])
        self.assertTrue(got[1].startswith(f"send a213/s1 WAKE ci-failed · {URL.format(213)} @ aaaaaaa"), got[1])
        self.assertNotIn("chief", got[2], "a session has no chief to tell")
        self.assertEqual(self.mine(213, 1)["ci"]["round"], 1, "a green read started the rounds over")


class RecheckTests(Wakes, unittest.TestCase):
    """Each effect goes on its PR's doc read again just before it, and only while that doc still asks for it: a hook
    that lands while another effect is out (a decline, a late ack) is seen by the next one."""

    def declines(self, n, k, when):
        """While a deliver request when(r) picks is out, session k declines PR n."""
        self.fx.during = lambda r: when(r) and wakes.decline(URL.format(n), conv(n, k), now=self.t)

    def told(self, n, close=False):
        return [r["request"]["conv"] for r in self.deliveries(n, close)]

    def test_a_subscriber_declined_while_another_is_told_the_end_is_told_nothing_and_closed_by_none(self):
        self.subscribe(141, 1, 2)
        self.declines(141, 2, lambda r: r.get("fyi") and r["conv"] == conv(141, 1))
        self.observe(141, state="MERGED", flags=())
        self.assertEqual((self.told(141), self.told(141, close=True)), ([conv(141, 1)], [conv(141, 1)]))
        st = self.state(141)
        self.assertEqual((list(st["told"]), "telling" in st, "ended" in st, self.mine(141, 2)),
                         ([conv(141, 1)], False, True, None))

    def test_an_end_notice_outstanding_for_a_declined_entry_is_retired_unsent(self):
        # As the cutover can carry it: Restate was telling session 2, which had declined.
        self.subscribe(142, 1, 2)
        self.decline(142, 2)
        self.put(142, lambda st: st.update(last=pr_state(142, state="MERGED", flags=()), telling={
            conv(142, 2): wakes.iso(self.t)}, told={conv(142, 1): wakes.iso(self.t)}))
        self.run_pass()
        st = self.state(142)
        self.assertEqual((self.told(142), self.told(142, close=True)), ([], []))
        self.assertEqual((list(st["told"]), "telling" in st, "ended" in st), ([conv(142, 1)], False, True))

    def test_the_cutovers_end_notice_to_an_entry_declined_since_goes_and_its_close_runs(self):
        # As the cutover writes it: Restate ended the PR six days ago and told its one subscriber, which declined
        # since, and its close was unfinished, so its notice goes again, whatever the entry did since, as Restate's
        # close went on; the close runs at that told, and the PR stays ended at Restate's end.
        self.subscribe(151, 1)
        self.decline(151, 1)
        at = wakes.iso(self.t - 6 * 86400)
        self.put(151, lambda st: st.update(last=pr_state(151, state="MERGED", flags=()), telling={conv(151, 1): at},
                                           told={conv(151, 1): at}, ended={"at": at}))
        self.later(60)
        st = self.state(151)
        self.assertEqual((st["ended"], "telling" in st, self.told(151), self.told(151, close=True)),
                         ({"at": at}, False, [conv(151, 1)], [conv(151, 1)]))
        self.assertEqual(self.mine(151, 1)["close"]["told"], at)

    def test_an_end_notice_answered_unknown_as_its_subscriber_declines_ends_the_pr_before_a_later_watch(self):
        # Session 1, the PR's one subscriber, declines while its end notice is out, and the notice answers unknown:
        # that answer retires it and ends the PR, so session 2's cos watch after it is told nothing and closed by none
        # at the PR's next read.
        self.subscribe(145, 1)
        self.fx.replies[conv(145, 1)] = "unknown"
        self.declines(145, 1, lambda r: r.get("fyi"))
        self.observe(145, state="CLOSED", flags=())
        self.assertEqual(([k for k in wakes.ENDS if k in self.state(145)], "due" in self.state(145)), (["ended"], False))
        self.fx.during = None
        self.subscribe(145, 2)
        self.observe(145, "c2", state="CLOSED", flags=())
        self.assertEqual((self.told(145), self.told(145, close=True)), ([conv(145, 1)], []))

    def test_a_subscriber_declined_while_its_own_end_notice_is_out_is_told_and_closed(self):
        # A notice that went is told at its end and arms its close, whether or not its entry declined since.
        self.subscribe(143, 1)
        self.declines(143, 1, lambda r: r.get("fyi"))
        self.observe(143, state="MERGED", flags=())
        self.assertEqual((self.told(143), self.told(143, close=True)), ([conv(143, 1)], [conv(143, 1)]))
        self.assertEqual((list(self.state(143)["told"]), "ended" in self.state(143)), ([conv(143, 1)], True))

    def test_a_lead_declined_while_another_close_is_out_still_gets_its_close(self):
        # A close goes while its PR reads ended at the end its lead was told, whether or not that lead declined since.
        self.subscribe(144, 1, 2)
        self.declines(144, 2, lambda r: r.get("close_idle") and r["conv"] == conv(144, 1))
        self.observe(144, state="MERGED", flags=())
        self.assertEqual((self.told(144), self.told(144, close=True)), ([conv(144, 1), conv(144, 2)],) * 2)
        self.assertEqual(self.mine(144, 2)["close"]["result"], "delivered")

    def test_a_watcher_declined_while_another_prs_duties_go_gets_no_re_request_and_no_ready_pop_up(self):
        for n in (145, 146):
            self.subscribe(n, 1)
        rerequest = self.fx.rerequest

        def declining(url, number, who):
            if number == 145:
                wakes.decline(URL.format(146), conv(146, 1), now=self.t)
            return rerequest(url, number, who)
        self.fx.rerequest = declining
        self.run_pass({URL.format(n): pr_facts(n, flags=(), review="APPROVED", rerequest=["alice"]) for n in (145, 146)})
        self.assertEqual((len(self.gh_posts(145)), len(self.popups(145))), (1, 1))
        self.assertEqual((self.gh_posts(146), self.popups(146)), ([], []))

    def test_a_re_request_whose_last_subscriber_declines_while_it_fails_pops_up_nothing_and_goes_again(self):
        # Its failure reached no one, so it is not marked: the next read stored with an entry to do it for asks again.
        self.subscribe(150, 1)
        rerequest = self.fx.rerequest

        def declining(url, number, who):
            self.fx.rerequest = rerequest
            wakes.decline(url, conv(150, 1), now=self.t)
            return False
        self.fx.rerequest = declining
        self.observe(150, flags=(), rerequest=["alice"])
        self.assertEqual((self.popups(150), "rerequested" in self.state(150)), ([], False))
        self.subscribe(150, 2)
        self.observe(150, "c2", flags=(), rerequest=["alice"])
        self.assertEqual((len(self.gh_posts(150)), self.state(150)["rerequested"]), (1, {"alice": "aaaaaaa1"}))

    def test_a_newer_read_that_is_not_stored_runs_no_duty_of_the_older_read(self):
        self.subscribe(147, 1)
        self.fx.failing.add("--notify")
        self.observe(147, flags=(), review="APPROVED")
        self.fx.failing.discard("--notify")

        with contextlib.redirect_stderr(io.StringIO()) as err, \
                mock.patch.object(wakes, "logs", side_effect=RuntimeError("logs broke")):
            self.observe(147, "c2", flags=("conflict",), review="APPROVED")
        self.assertIn("observed: RuntimeError: logs broke", err.getvalue())
        self.assertEqual((len(self.popups(147)), self.state(147)["last"]["flags"]), (1, []),
                         "the failed ready pop-up of the older read alone")

    def test_a_missed_wake_answered_while_another_prs_pop_up_goes_pops_up_nothing(self):
        for n in (148, 149):
            last = pr_state(n)
            wakes.subscribe(URL.format(n), sub(n, 1), now=self.t)
            self.put(n, lambda st, n=n, last=last: st.update(
                subscribers=[dict(s, status="offline") for s in st["subscribers"]], last=last,
                missed={"key": last["wake_key"]}, delivered={last["wake_key"]: conv(n, 1)}))
        popup = self.fx.popup

        def acking(text):
            if URL.format(148) in text:
                wakes.ack(URL.format(149), conv(149, 1), "handled it on GitHub", False, fx=self.fx, now=self.t)
            return popup(text)
        self.fx.popup = acking
        self.run_pass()
        self.assertEqual((len(self.popups(148)), self.popups(149), "missed" in self.state(149)), (1, [], False))


class LastReadTests(Wakes, unittest.TestCase):
    """With no rule set, a wake is sent, shown at a resume, timed and popped up only while the PR's last read shows it,
    in that read's words. A state that another read replaced waits SETTLE_MIN here."""
    SETTLE_MIN = "5"
    THREADS, CHANGES = {"flags": ("review-threads",), "threads": [THREAD]}, {"flags": ("changes-requested",)}

    def missed(self, n, reached=True):
        """Session 1's wake on PR n, about its thread, went unanswered, or, not reached, failed: it is missed."""
        self.live(n, 1, reached)
        self.call_subscribe(n, sub(n, 1))
        for _ in range(2):
            self.observe(n, **self.THREADS)
        self.live(n, 1, False)
        self.later(600)
        self.assertEqual((self.told(n), "missed" in self.state(n)), ([(1, "delivered" if reached else "failed")], True))

    def told(self, n):
        return [(int(r["request"]["conv"][-1]), r["reply"]["result"]) for r in self.deliveries(n)]

    def test_a_missed_wake_that_another_state_replaced_is_not_popped_up(self):
        self.fx.failing.add("--notify")  # so each pop-up stays owed
        self.missed(701)
        self.observe(701, **self.CHANGES)
        before = len(self.popups(701))
        self.later(1)
        self.assertEqual(len(self.popups(701)), before, "the new state is not settled, the old one is gone")
        self.observe(701, **self.CHANGES)
        self.assertIn(" needs changes-requested and no subscriber", self.popups(701)[before])

    def test_a_missed_wake_that_another_state_replaced_is_not_shown_at_a_resume(self):
        self.missed(702)
        self.observe(702, **self.CHANGES)
        self.live(702, 1)
        self.assertEqual(self.session(702, 1, True), [])
        self.observe(702, **self.CHANGES)
        self.assertEqual([r["request"]["packet"].split(" ")[1] for r in self.deliveries(702)],
                         ["review-threads", "changes-requested"])

    def test_a_wake_shown_at_a_resume_is_in_the_words_of_the_last_read(self):
        self.missed(703)
        self.observe(703, flags=("review-threads",), threads=[dict(THREAD, body="leave the name alone")])
        self.live(703, 1)
        [(_, text)] = self.session(703, 1, True)
        self.assertIn("leave the name alone", text)
        self.assertNotIn("rename this", text)

    def test_the_ack_timer_of_a_wake_the_pr_no_longer_shows_takes_nobody_offline(self):
        self.subscribe(704, 1)
        for state in (self.THREADS, self.CHANGES, self.THREADS):  # the last one was sent before, so it is not sent again
            for _ in range(2):
                self.observe(704, **state)
        self.later(600)
        self.assertEqual(self.told(704), [(1, "delivered")] * 2)
        self.assertEqual(self.statuses(704), [("1", "active", None)])

    def test_a_failed_checks_log_is_read_once_per_run_and_again_while_gh_could_not_and_nobody_got_the_wake(self):
        read, lines = [], [["(log not read: gh timed out)"], ["boom"], ["bang"]]

        def log_tail(url, check, budget):
            read.append(check)
            return lines.pop(0)
        first, again = ({"flags": ("ci-failed",), "checks": {"failed": [{"name": "unit", "url": f"https://ci.example/{r}"}]}}
                        for r in (1, 2))
        self.subscribe(713, 1)
        with mock.patch.object(prstate, "log_tail", log_tail):
            for checks in (first, first, first, again, again, again):
                self.observe(713, **checks)
        self.assertEqual(read, ["https://ci.example/1"] * 2 + ["https://ci.example/2"])
        self.assertEqual([r["request"]["packet"].split("\n")[2] for r in self.deliveries(713)], ["  boom", "  bang"])

    def test_a_log_gh_could_not_read_is_not_tried_again_once_the_wake_is_missed(self):
        with mock.patch.object(prstate, "log_tail", return_value=["(log not read: gh timed out)"]) as tail:
            for _ in range(2):
                self.observe(728, flags=("ci-failed",))
            self.assertIn("missed", self.state(728))
            read = tail.call_count
            for _ in range(3):
                self.observe(728, flags=("ci-failed",))
        self.assertEqual(tail.call_count, read)

    def test_a_closed_prs_logs_are_not_read_and_those_of_a_read_under_a_rule_are_kept(self):
        read = []
        failed = {"flags": ("ci-failed",), "checks": {"failed": [{"name": "unit", "url": "https://ci.example/1"}]}}

        def rules_end(doc, s, fx, pick=wakes.logs):
            got = pick(doc, s, fx)
            with wakes.editing(*rules.ROW) as table:
                rules.put(table, "o/r#716", "kinds", None, self.t)
            return got
        with mock.patch.object(prstate, "log_tail", lambda url, check, budget: read.append(url) or ["boom"]):
            self.subscribe(715, 1)
            self.observe(715, state="CLOSED", **failed)
            self.assertEqual(read, [])
            self.subscribe(716, 1)
            self.observe(716, **failed)
            with wakes.editing(*rules.ROW) as table:
                rules.put(table, "o/r#716", "kinds", {"value": "-ci-failed", "by": "shell", "at": wakes.iso(self.t),
                                                      "expires": None}, self.t)
            with mock.patch.object(wakes, "logs", rules_end):
                self.observe(716, **failed)
            for _ in range(2):
                self.observe(716, **failed)
        self.assertEqual(len(read), 1)
        self.assertEqual([r["request"]["packet"].split("\n")[2] for r in self.deliveries(716)], ["  boom"])

    def test_a_missed_wake_that_another_state_replaced_can_still_be_answered(self):
        self.missed(711)
        self.observe(711, **self.CHANGES)
        self.assertTrue(self.ack(711, 1)["acked"])
        self.assertNotIn("missed", self.state(711))

    def test_a_session_that_resumes_while_its_missed_wake_goes_to_another_is_shown_it_and_nobody_gets_it_again(self):
        for n, result in ((705, "delivered"), (706, "failed"), (707, "unknown")):
            self.missed(n)
            self.fx.replies[conv(n, 2)], shown = result, []

            def resumes(r, n=n, shown=shown):
                self.fx.during = None
                self.live(n, 1)
                for _ in range(2):  # the second hook of one resume shows nothing
                    shown.extend(wakes.session(conv(n, 1), True, now=self.t))
            self.fx.during = resumes
            self.call_subscribe(n, sub(n, 2))
            for _ in range(5):
                self.t += 60
                self.observe(n, **self.THREADS)
            self.assertEqual((len(shown), self.told(n), self.state(n)["owner"]),
                             (1, [(1, "delivered"), (2, result)], conv(n, 1)))

    def test_a_session_that_resumes_before_a_pass_sends_the_wake_to_another_is_shown_it(self):
        self.missed(718)
        self.live(718, 2)
        wakes.subscribe(URL.format(718), sub(718, 2), now=self.t)
        self.live(718, 1)
        self.assertEqual(len(self.session(718, 1, True)), 1)
        self.run_pass()
        self.assertEqual(self.told(718), [(1, "delivered")])
        self.assertEqual(self.state(718)["owner"], conv(718, 1))

    def test_a_hook_that_lands_before_a_chosen_send_stops_it(self):
        self.missed(720)
        self.live(720, 2)
        wakes.subscribe(URL.format(720), sub(720, 2), now=self.t)
        shown = []

        def resumes(*args, send=wakes.offer_wake):
            self.live(720, 1)
            shown.extend(wakes.session(conv(720, 1), True, now=self.t))
            send(*args)
        with mock.patch.object(wakes, "offer_wake", resumes):
            self.run_pass()
        self.assertEqual((len(shown), self.told(720)), (1, [(1, "delivered")]))

    def test_a_missed_wake_cannot_be_answered_once_it_is_to_go_to_another_session_though_a_rule_starts(self):
        for n, sending in ((721, False), (722, True)):
            self.missed(n)
            self.live(n, 2)
            got = []

            def acks(_, n=n):
                with wakes.editing(*rules.ROW) as table:
                    rules.put(table, f"o/r#{n}", "kinds", {"value": "-review-threads", "by": "shell",
                                                           "at": wakes.iso(self.t), "expires": None}, self.t)
                got.append(self.ack(n, 1)["acked"])
            if sending:
                self.fx.during = acks
                self.call_subscribe(n, sub(n, 2))
                self.fx.during = None
            else:
                wakes.subscribe(URL.format(n), sub(n, 2), now=self.t)
                got.append(self.ack(n, 1)["acked"])
                self.run_pass()
            self.assertEqual((got, self.told(n)[-1], self.state(n)["owner"]), ([False], (2, "delivered"), conv(n, 2)))

    def test_a_session_that_resumes_elsewhere_during_a_send_to_where_it_ran_is_shown_the_wake_at_once(self):
        self.missed(729)
        shown = []

        def resumes(r):
            self.fx.during = None
            shown.extend(wakes.session(conv(729, 1), True, now=self.t))
        self.fx.during = resumes
        self.fx.replies[conv(729, 1)] = "failed"
        self.call_subscribe(729, sub(729, 1))
        self.assertEqual((len(shown), self.state(729)["owner"]), (1, conv(729, 1)))
        for _ in range(3):
            self.t += 60
            self.observe(729, **self.THREADS)
        self.assertEqual(self.told(729), [(1, "delivered"), (1, "failed")])

    def test_a_missed_or_held_wake_holds_the_packet_an_older_cos_reads(self):
        self.missed(732)
        self.subscribe(723, 1)
        for flags in (("conflict",), ("review-threads",)):
            for _ in range(2):
                self.observe(723, flags=flags)
        for n, field in ((732, "missed"), (723, "pending")):
            doc = self.state(n)
            self.assertEqual(doc["wake"], {"key": doc[field]["key"], "packet": "WAKE " + doc[field]["key"]})
        self.assertIn("packet", self.state(732)["missed"])

    def test_a_missed_wake_shown_at_a_resume_after_another_was_offered_is_the_one_an_older_cos_would_hand_on(self):
        self.missed(725)
        self.live(725, 1)
        self.fx.replies[conv(725, 1)] = "unknown"
        for state in (self.CHANGES, self.CHANGES, self.THREADS):
            self.observe(725, **state)
        self.assertEqual(self.told(725), [(1, "delivered"), (1, "unknown")])
        self.assertEqual(len(self.session(725, 1, True)), 1)
        doc = self.state(725)
        self.assertEqual((doc["pending"]["phase"], doc["wake"]["key"]), ("delivered", doc["pending"]["key"]))

    def test_a_wake_a_session_had_is_not_sent_again_when_that_session_ends_as_a_read_takes_its_place(self):
        self.subscribe(724, 1, 2)
        for _ in range(2):
            self.observe(724, **self.THREADS)

        def ends(doc, s, fx, pick=wakes.logs):
            self.live(724, 1, False)
            list(wakes.session(conv(724, 1), False, now=self.t))
            return pick(doc, s, fx)
        with mock.patch.object(wakes, "logs", ends):
            self.observe(724, flags=())
        for _ in range(3):
            self.observe(724, **self.THREADS)
        self.assertEqual(self.told(724), [(1, "delivered")])


    def test_a_wake_handed_on_as_a_read_shows_a_state_its_last_read_did_not_goes_to_the_next_session(self):
        # The last read shows threads session 1 answered, so the conflict it holds waits; the next read's checks fail.
        self.subscribe(733, 1, 2)
        for _ in range(2):
            self.observe(733, **self.THREADS)
        self.ack(733, 1)
        for _ in range(2):
            self.observe(733, flags=("conflict",))
        self.observe(733, **self.THREADS)

        def ends(doc, s, fx, pick=wakes.logs):
            self.live(733, 1, False)
            list(wakes.session(conv(733, 1), False, now=self.t))
            return pick(doc, s, fx)
        with mock.patch.object(wakes, "logs", ends):
            self.observe(733)
        for _ in range(3):
            self.observe(733, flags=("conflict",))
        self.assertEqual(self.told(733)[-1], (2, "delivered"))
        self.assertIn("WAKE conflict ", self.sends(733)[-1])


class DeliverTests(Wakes, unittest.TestCase):
    """Each wake goes to its session through this machine's deliver, resuming it when it is gone."""

    def test_a_live_session_gets_its_wake_from_its_machines_host(self):
        self.subscribe(401, 1, 2)
        s = self.observe(401)
        [got] = self.deliveries(401)
        req = got["request"]
        self.assertEqual(got["reply"]["result"], "delivered")
        self.assertEqual({k: v for k, v in req.items() if k not in ("id", "packet")},
                         {"conv": conv(401, 1), "pane": "block:401-1", "cwd": "/w/401/1", "resume": True,
                          "same": f"{URL.format(401)} {s['wake_key']}"})
        self.assertTrue(req["packet"].startswith(f"WAKE ci-failed · {URL.format(401)}"), req["packet"])
        self.assertEqual(after_do(req["packet"]), footer("a401/s2"))
        self.assertEqual(self.sends(401), [f"send a401/s1 {req['packet']}"])
        st = self.state(401)
        self.assertEqual((st["owner"], st["pending"]["phase"]), (conv(401, 1), "delivered"))
        self.assertEqual(self.mine(401, 1)["wake"]["key"], s["wake_key"])
        self.later(3)
        self.observe(401, "c2")
        self.assertEqual((len(self.deliveries(401)), len(self.sends(401))), (1, 1), "a delivered wake is never sent again")

    def test_a_gone_session_is_resumed_with_its_wake_and_owns_it(self):
        self.subscribe(402, 1, 2)
        self.live(402, 1, live=False)
        self.fx.resumable.add(conv(402, 1))
        self.observe(402)
        [got] = self.deliveries(402)
        self.assertEqual((got["request"]["conv"], got["request"]["resume"], got["reply"]["result"]),
                         (conv(402, 1), True, "resumed"))
        self.assertEqual(self.sends(402), [], "a resumed session gets the packet as its prompt, not a Reason send")
        st = self.state(402)
        self.assertEqual((st["owner"], st["pending"]["to"], st["pending"]["phase"]), (conv(402, 1),) * 2 + ("delivered",))
        self.assertEqual(self.statuses(402), [("1", "active", None), ("2", "active", None)])
        # Its resume's SessionStart hook finds the wake it started with: printed too, it would come twice.
        self.assertEqual(self.session(402, 1, True, pane="block:new", cwd="/w/402/1"), [])

    def test_a_failed_delivery_goes_to_the_next_candidate(self):
        self.subscribe(403, 1, 2)
        self.fx.replies[conv(403, 1)] = "failed"
        self.observe(403)
        self.assertEqual([(r["request"]["conv"], r["reply"]["result"]) for r in self.deliveries(403)],
                         [(conv(403, 1), "failed"), (conv(403, 2), "delivered")])
        self.assertEqual(self.statuses(403), [("1", "offline", "deliver failed: the reply set"), ("2", "active", None)])
        self.assertEqual(self.state(403)["owner"], conv(403, 2))

    def test_a_wake_end_notice_or_close_that_does_not_deliver_logs_one_line_naming_its_session_and_cause(self):
        url, (one, two) = URL.format(405), (conv(405, 1), conv(405, 2))
        self.subscribe(405, 1, 2)
        self.fx.replies[one] = "failed"
        self.fx.closes[("close_idle", two)] = "failed: cos close refused\x1b[2J"
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.observe(405)
            self.observe(405, state="MERGED", flags=())
        self.assertEqual(err.getvalue().splitlines(), [
            f"cos wakes: PR {url}: the wake to {one} went failed: the reply set",
            f"cos wakes: PR {url}: the end notice to {one} went failed: the reply set",
            f"cos wakes: PR {url}: the close_idle to {two} went failed: cos close refused"])
        self.assertEqual(self.statuses(405)[0], ("1", "offline", "deliver failed: the reply set"))

    def test_a_failed_antigravity_wake_pops_up_at_once_with_its_cause_and_names_no_reopen_for_an_open_pane(self):
        import agy
        one, cause = "antigravity:a1", f"{agy.OPEN} its prompt holds a draft: send or clear it"
        needs = f"send --notify me cos {URL.format(410)} needs ci-failed and no subscriber can take it."
        opened = f" {one} in /w/410/1: {cause}."
        closed = " Reopen one: cd /w/410/2 && agy --conversation a2 (gone here)"
        claude = "cd /w/410/3 && claude --resume c410-3"
        for n, (whys, said) in enumerate((((cause,), opened), ((None, "gone here"), closed),
                                          ((cause, "gone here"), f"{closed}.{opened}"),
                                          ((None, None, "gone here"), f" Reopen one: {claude}"))):
            with self.subTest(whys=whys):
                n += 410
                replies = {}
                for k, why in enumerate(whys, 1):
                    if why:
                        more = {} if k == 3 else {"conv": f"antigravity:a{k}"}
                        self.call_subscribe(n, sub(n, k, **more))
                        replies[more.get("conv", conv(n, k))] = why
                with mock.patch.object(self.fx, "deliver", lambda r: ("failed", replies[r["conv"]])), \
                        contextlib.redirect_stderr(io.StringIO()):
                    self.observe(n)
                self.assertEqual(self.popups(n), [(needs + said).replace("410", str(n))], "with no ack delay waited")

    def test_an_antigravity_cause_and_worktree_are_shown_escaped(self):
        import agy
        for k in (1, 2):
            self.call_subscribe(420, sub(420, k, conv=f"antigravity:e{k}", worktree="/w\x1b[2J" if k == 1 else "/w"))
        with mock.patch.object(self.fx, "deliver", lambda r: (
                "failed", f"{agy.OPEN if r['conv'][-1] == '1' else 'gone'} x\n\u061c")), \
                contextlib.redirect_stderr(io.StringIO()):
            self.observe(420)
        [pop] = self.popups(420)
        self.assertTrue(pop.isprintable(), ascii(pop))
        self.assertIn('in "/w\\u001b[2J": ', pop)
        self.assertIn('--conversation e2 ("gone x\\n\\u061c")', pop)

    def test_an_offer_whose_session_unwatches_while_another_delivers_goes_to_the_next_unsent(self):
        self.subscribe(406, 1, 2)
        self.subscribe(407, 1, 2)
        self.fx.during = lambda r: r["conv"] == conv(406, 1) and wakes.decline(URL.format(407), conv(407, 1), now=self.t)
        self.run_pass({URL.format(n): pr_facts(n) for n in (406, 407)})
        self.assertEqual([r["request"]["conv"] for r in self.deliveries(407)], [conv(407, 2)])
        self.assertEqual(self.state(407)["owner"], conv(407, 2))
        # A take meanwhile makes another offer: the one queued before it goes unsent.
        self.subscribe(408, 1, 2)
        self.fx.during = lambda r: r["conv"] == conv(406, 1) and wakes.subscribe(URL.format(408), sub(408, 2), True,
                                                                                 now=self.t)
        self.run_pass({URL.format(n): pr_facts(n, sha="bbbbbbb2") for n in (406, 408)})
        self.assertEqual([r["request"]["conv"] for r in self.deliveries(408)], [conv(408, 2)])

    def test_an_unknown_or_busy_reply_holds_the_wake_and_retries_it(self):
        # busy answers a close_idle request only: to a wake it is no deliver answer.
        for n, result in ((404, "unknown"), (409, "busy")):
            with self.subTest(result=result):
                self.subscribe(n, 1, 2)
                self.fx.replies[conv(n, 1)] = result
                self.observe(n)
                st = self.state(n)
                self.assertEqual([k for k in ("owner", "pending", "missed") if k in st], [])
                self.assertEqual(self.statuses(n), [("1", "active", None), ("2", "active", None)])
                self.assertEqual(self.sends(n), [])
                del self.fx.replies[conv(n, 1)]
                self.backoff_due(n)
                self.observe(n, "c2")
                first, second = self.deliveries(n)
                self.assertEqual([r["request"]["conv"] for r in (first, second)], [conv(n, 1)] * 2)
                self.assertEqual((self.state(n)["owner"], len(self.sends(n))), (conv(n, 1), 1))

    def test_an_end_notice_its_machine_cannot_read_or_never_answers_is_retried_for_that_subscriber_only(self):
        self.subscribe(410, 1, 2, 3)
        self.fx.replies.update({conv(410, 2): "unknown", conv(410, 3): "busy"})  # no deliver answer to an end notice
        self.observe(410, state="CLOSED", flags=())
        self.assertEqual(list(self.state(410)["told"]), [conv(410, 1)])
        self.assertNotIn("ended", self.state(410))
        self.fx.replies.clear()
        self.observe(410, "c2", state="CLOSED", flags=())
        got = [(r["request"]["conv"][-1], r["reply"]["result"]) for r in self.deliveries(410)]
        self.assertEqual((sorted(got[:3]), sorted(got[3:])),
                         ([("1", "delivered"), ("2", "unknown"), ("3", "busy")], [("2", "delivered"), ("3", "delivered")]))
        self.assertEqual(sorted(self.state(410)["told"]), [conv(410, k) for k in (1, 2, 3)])
        self.assertIn("ended", self.state(410))

    def test_an_end_notice_to_a_gone_session_resumes_nothing_and_is_given_up(self):
        self.subscribe(411, 1)
        self.call_subscribe(411, sub(411, 2, address="", via="push"))
        self.fx.resumable.add(conv(411, 2))
        self.observe(411, state="MERGED", flags=())
        got = {r["request"]["conv"]: (r["request"]["resume"], r["request"].get("fyi"), r["reply"]["result"])
               for r in self.deliveries(411)}
        self.assertEqual(got, {conv(411, 1): (False, URL.format(411), "delivered"),
                               conv(411, 2): (False, URL.format(411), "failed")})
        self.assertEqual([e.split()[1] for e in self.sends(411)], ["a411/s1"])
        self.assertIn("ended", self.state(411))
        self.assertEqual(self.mine(411, 2)["close"]["notice"], "gone")
        self.observe(411, "c2", state="MERGED", flags=())
        self.assertEqual(len(self.deliveries(411)), 2)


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

    def test_feedback_waits_for_every_pending_check_but_github_actions_own(self):
        for flags in (("review-threads",), ("pr-comments",), ("changes-requested",), ("conflict", "review-threads")):
            for ci_only in (True, False, None):  # None: a state stored without the field
                with self.subTest(flags=flags, ci_only=ci_only):
                    s = pr_state(1, flags=flags, checks={"rollup": "PENDING", "pending": ["e2e"],
                                                         "pending_ci_only": ci_only})
                    if ci_only is None:
                        del s["checks"]["pending_ci_only"]
                    due, record = prstate.wake_due(s, None, 1000)
                    self.assertEqual(due, False)
                    self.assertEqual(prstate.wake_due(s, record, 1060)[0], ci_only is True)
                    self.assertEqual(prstate.wake_due(s, record, 1600)[0], True)

    def test_a_failed_check_alone_or_beside_feedback_waits_for_github_actions_too(self):
        for flags in (("ci-failed",), ("ci-failed", "review-threads")):
            with self.subTest(flags):
                s = pr_state(1, flags=flags, checks={"pending": ["e2e"], "pending_ci_only": True})
                _, record = prstate.wake_due(s, None, 1000)
                self.assertEqual([prstate.wake_due(s, record, t)[0] for t in (1060, 1599, 1600)], [False, False, True])

    def test_a_conflict_alone_is_due_at_once(self):
        self.assertEqual(self.due(None, 1000, flags=("conflict",), pending=["e2e"])[0], True)
        self.assertEqual(self.due(None, 1000, flags=("conflict", "ci-failed"))[0], False)


class SettleTests(Wakes, unittest.TestCase):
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
        self.assertTrue(got[0].startswith(f"send a201/s1 WAKE review-threads+pr-comments · {URL.format(201)}"), got[0])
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

    def test_feedback_goes_while_ci_runs_and_only_a_failure_of_it_sends_another_wake(self):
        for n, ended, sent in ((208, {"rollup": "SUCCESS"}, 1),
                               (209, {"rollup": "FAILURE", "failed": [UNIT, E2E]}, 2)):
            with self.subTest(ended):
                feedback = ("review-threads",)
                running = {"rollup": "PENDING", "pending": ["unit", "e2e"], "pending_ci_only": True}
                self.subscribe(n, 1)
                self.observe(n, "c1", flags=feedback, checks=running)
                self.assertEqual(self.sends(n), [])
                self.observe(n, "c2", flags=feedback, checks=running)
                self.assertEqual([e.split(" · ")[0] for e in self.sends(n)], [f"send a{n}/s1 WAKE review-threads"])
                self.observe(n, "c3", flags=feedback, checks=running)
                flags = ("ci-failed", *feedback) if "failed" in ended else feedback
                if "failed" in ended:
                    one = {"rollup": "FAILURE", "failed": [UNIT], "pending": ["e2e"], "pending_ci_only": True}
                    for cycle in ("c4", "c5"):
                        self.observe(n, cycle, flags=flags, checks=one)
                    self.assertEqual(len(self.sends(n)), 1, "it waits for e2e")
                for cycle in ("c6", "c7", "c8"):
                    self.observe(n, cycle, flags=flags, checks=ended)
                got = self.sends(n)
                self.assertEqual(len(got), sent)
                self.assertEqual([line for line in got[-1].split("\n") if line.startswith("failed: ")],
                                 [f"failed: {c['name']}" for c in ended.get("failed", ())])

    def test_a_round_whose_comments_come_in_two_parts_while_a_bots_check_runs_is_one_wake(self):
        self.subscribe(210, 1)
        both = {"flags": ("review-threads", "pr-comments"), "threads": [THREAD], "comments": [COMMENT]}
        running = {"rollup": "PENDING", "pending": ["unit", "cubic"], "pending_ci_only": False}
        for cycle in ("c1", "c2"):
            self.observe(210, cycle, flags=("review-threads",), checks=running)
        for cycle in ("c3", "c4"):
            self.observe(210, cycle, checks=running, **both)
        self.assertEqual(self.sends(210), [])
        for cycle in ("c5", "c6"):
            self.observe(210, cycle, checks={"rollup": "PENDING", "pending": ["unit"], "pending_ci_only": True}, **both)
        [wake] = self.sends(210)
        self.assertIn("rename this", wake)
        self.assertIn("and add a test", wake)

    def test_a_pr_an_earlier_build_stored_holds_while_its_checks_run_and_wakes_nobody_again(self):
        def older(st):
            st["last"].pop("mark")
            st["last"]["checks"].pop("pending_ci_only")
        running = {"rollup": "PENDING", "pending": ["e2e"], "pending_ci_only": False}
        self.subscribe(211, 1)
        self.observe(211, "c1", flags=("review-threads",), checks=running)
        self.put(211, older)
        self.observe(211, "c2", flags=("review-threads",), checks=running)
        self.assertEqual(self.sends(211), [])
        for cycle in ("c3", "c4"):
            self.observe(211, cycle, flags=("review-threads",))
            self.put(211, older)
        self.assertEqual(len(self.sends(211)), 1)
        for cycle in ("c5", "c6"):
            self.observe(211, cycle, flags=("review-threads",), checks=dict(running, pending_ci_only=True))
        self.assertEqual(len(self.sends(211)), 1, "the upgrade's reads: the same state, no wake again")

    def test_a_hung_check_holds_the_wake_only_until_the_cap(self):
        self.subscribe(203, 1)
        hung = {"rollup": "FAILURE", "failed": [UNIT], "pending": ["e2e"], "pass": 0}
        self.observe(203, "c1", checks=hung)
        self.observe(203, "c2", checks=hung)
        self.assertEqual(self.sends(203), [])
        self.t += 6.5
        self.observe(203, "c3", checks=hung)
        self.assertEqual(len(self.sends(203)), 1)

    def test_a_conflict_alone_wakes_at_once(self):
        self.subscribe(204, 1)
        self.observe(204, flags=("conflict",), checks={"failed": [], "pending": ["e2e"]})
        got = self.sends(204)
        self.assertEqual(len(got), 1)
        self.assertTrue(got[0].startswith(f"send a204/s1 WAKE conflict · {URL.format(204)}"), got[0])

    def test_a_sessions_settle_is_kept_until_delivery_so_the_read_after_a_failed_one_is_due_at_once(self):
        self.subscribe(206, 1)
        self.fx.failing.add("a206/s1")
        self.observe(206, "c1")
        self.observe(206, "c2")
        self.assertEqual(self.statuses(206), [("1", "offline", "deliver failed: send failed")])
        self.fx.failing.discard("a206/s1")
        self.backoff_due(206)
        # A check rerun now pending would hold a key seen once until the cap; the kept settle makes it due at once.
        self.observe(206, "c3", checks={"rollup": "FAILURE", "failed": [UNIT], "pending": ["e2e"], "pass": 0})
        self.assertEqual([e.split()[1] for e in self.sends(206) if not e.startswith("send --notify")],
                         ["a206/s1", "a206/s1"])
        self.assertEqual(self.state(206)["owner"], conv(206, 1))

    def test_a_held_wake_or_a_running_check_reads_at_the_hot_delay_and_an_idle_pr_at_the_cold(self):
        self.subscribe(207, 1)
        with mock.patch.object(wakes, "POLL", 3600):
            self.observe(207, "c1")
            self.assertEqual(self.state(207)["due"], self.t + wakes.HOT, "held to settle: its confirming read")
            self.observe(207, "c2", flags=())
            self.assertEqual(self.state(207)["due"], self.t + 3600, "idle")
            self.observe(207, "c3", flags=(), checks={"pending": ["e2e"]})
            self.assertEqual(self.state(207)["due"], self.t + wakes.HOT, "a running check")


class SettleAckTests(Wakes, unittest.TestCase):
    ACK_S = "3"
    SETTLE_MIN = "0.2"

    def test_a_new_key_held_to_settle_retires_the_pending_wake_so_its_timer_fails_nobody_over(self):
        self.subscribe(205, 1, 2)
        self.observe(205, "c1", flags=("conflict",))
        self.assertEqual(self.state(205)["pending"]["to"], conv(205, 1))
        self.observe(205, "c2", checks={"rollup": "FAILURE", "failed": [UNIT], "pending": ["e2e"], "pass": 0})
        self.later(3)
        self.assertEqual((self.statuses(205), len(self.sends(205))), ([("1", "active", None), ("2", "active", None)], 1))


class BranchPushTests(Wakes, unittest.TestCase):
    """No read of the PR after the first, so only a push on its branch can carry a push to it."""
    ACK_S, POLL_S = "3", "3600"

    def push(self, n, k, sha, at, branch="feat"):
        """k pushes sha at seconds after the test began, on o/r's branch."""
        self.live(n, k)
        wakes.push("o/r", branch, sub(n, k, via="push", push={"sha": sha, "at": int(self.t) + at}), now=self.t)
        self.run_pass()

    def promote(self, n, branch="feat"):
        """A read of the branch's tree URL finds PR n open on it."""
        self.run_pass({f"https://github.com/o/r/tree/{branch}": pr_facts(n, branch=branch)})

    def branch(self, name):
        return wakes.read().get(("Branch", f"o/r {name}"), {})

    def test_the_owners_push_on_a_promoted_branch_acks_its_wake_with_no_tick(self):
        self.push(301, 1, "p1", 10)
        self.push(301, 2, "p1", 9)
        self.promote(301)
        self.assertEqual([s["conv"] for s in self.state(301)["subscribers"]], [conv(301, 1), conv(301, 2)])
        self.observe(301)
        self.assertEqual(self.state(301)["pending"]["to"], conv(301, 1))
        self.push(301, 1, "p2", 20)
        self.later(3)
        st = self.state(301)
        self.assertEqual(self.statuses(301), [("1", "active", None), ("2", "active", None)])
        self.assertEqual(("pending" in st, st["owner"], st["subscribers"][0]["push"], len(self.sends(301))),
                         (False, conv(301, 1), {"sha": "p2", "at": int(self.t) - 3 + 20}, 1))

    def test_a_push_forwarded_to_an_open_pr_still_waits_on_the_branch_for_the_poller(self):
        # The PR may have merged on GitHub with no read yet, and the branch been reused: the loop must still see it.
        self.push(305, 1, "s1", 10, branch="unseen")
        self.promote(305, branch="unseen")
        self.assertTrue(self.state(305).get("subscribers"))
        self.push(305, 1, "s2", 20, branch="unseen")
        at = int(self.t) + 20
        self.assertEqual(self.state(305)["subscribers"][0]["push"], {"sha": "s2", "at": at})
        self.assertEqual([s["push"] for s in self.branch("unseen")["subscribers"]], [{"sha": "s2", "at": at}])
        self.assertIn("due", self.branch("unseen"), "the branch is read again")
        self.promote(306, branch="unseen")
        self.assertEqual(self.state(306)["subscribers"][0]["push"], {"sha": "s2", "at": at})

    def test_a_push_after_the_pr_ended_stays_on_the_branch_for_its_next_pr(self):
        self.push(302, 1, "q1", 10, branch="reuse")
        self.promote(302, branch="reuse")
        self.assertTrue(self.state(302).get("subscribers"))
        self.observe(302, state="MERGED", flags=())
        self.assertIn("ended", self.state(302))
        self.push(302, 1, "q2", 20, branch="reuse")
        self.assertEqual(self.state(302)["subscribers"][0]["push"], {"sha": "q1", "at": int(self.t) + 10})
        self.assertEqual([s["push"] for s in self.branch("reuse")["subscribers"]], [{"sha": "q2", "at": int(self.t) + 20}])
        self.assertIn("due", self.branch("reuse"))
        self.promote(303, branch="reuse")
        self.assertEqual(self.state(303)["subscribers"][0]["push"], {"sha": "q2", "at": int(self.t) + 20})

    def test_prune_clears_a_promoted_branch_a_week_after_its_last_push(self):
        self.push(304, 1, "r1", 0, branch="idle")
        self.promote(304, branch="idle")
        self.assertTrue(self.state(304).get("subscribers"))
        self.later(wakes.PRUNE_S - 1)
        self.assertIn("pr", self.branch("idle"), "a second short of a week")
        self.later(1)
        self.assertEqual(self.branch("idle"), {})
        self.push(304, 1, "r2", 0, branch="idle")
        self.assertEqual(self.state(304)["subscribers"][0]["push"]["sha"], "r1")


# #288 at 0f1d584a: green, mergeable, no review required, and one bot review that found nothing, its body unanswered.
REVIEW = {"kind": "review", "id": "R1", "author": "cubic-dev-ai", "body": "No issues found", "url": "u3", "bot": True}
NO_FINDINGS = {"flags": ("pr-comments",), "review": "NONE", "comments": [REVIEW]}


class AckAnswersCommentsTests(Wakes, unittest.TestCase):
    """cos ack answers the PR comments its wake named, at that head: they leave the state, and nothing else does."""

    def wakes(self, n):
        return [e for e in self.sends(n) if not e.startswith("send --notify")]

    def acked(self, n, k=1, **kw):
        """PR n read with kw, its wake acked by session k, then read again: its doc."""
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
        self.assertEqual((st["ready"]["sha"], st["ready"]["checks"]), ("aaaaaaa1", "SUCCESS"))
        [item] = [i for i in review_queue.watch_items(wakes.read()) if i["pr"] == URL.format(230)]
        self.assertEqual((item["kind"], item["sha"], item["status"]["status"]), ("ready", "aaaaaaa1", "ok"))
        self.assertEqual(len(self.wakes(230)), 1)
        self.assertIn("is ready to merge", self.popups(230)[0])
        self.observe(230, "c3", **NO_FINDINGS)
        self.assertEqual(len(self.popups(230)), 1, "once per head")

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
        self.assertTrue(first.startswith(f"send a244/s1 WAKE ci-failed+pr-comments · {URL.format(244)}"), first)
        self.assertTrue(again.startswith(f"send a244/s1 WAKE ci-failed · {URL.format(244)}"), again)
        self.assertTrue(self.ack(244, 1)["acked"])
        self.observe(244, "c3", **dict(NO_FINDINGS, flags=("ci-failed", "pr-comments")))
        self.assertEqual(len(self.wakes(244)), 2, "the second ack answers the rest")

    def test_an_ack_of_a_mixed_wake_leaves_a_state_that_already_woke_its_session_at_this_head_quiet(self):
        self.subscribe(245, 1)
        self.observe(245, "c0", **dict(NO_FINDINGS, flags=("ci-failed",), comments=[]))
        st = self.acked(245, **dict(NO_FINDINGS, flags=("ci-failed", "pr-comments")))
        self.assertEqual(st["last"]["flags"], ["ci-failed"])
        self.assertEqual([w.split(" · ")[0] for w in self.wakes(245)],
                         ["send a245/s1 WAKE ci-failed", "send a245/s1 WAKE ci-failed+pr-comments"])

    def test_an_ack_that_lands_while_a_reads_logs_are_read_is_read_with_that_read(self):
        # The logs are read outside the transaction; the ack lands meanwhile, and the read is derived again in it.
        self.subscribe(246, 1)
        self.observe(246, "c1", **NO_FINDINGS)

        def acks(*args, read=wakes.logs):
            self.assertTrue(self.ack(246, 1)["acked"])
            return read(*args)
        with mock.patch.object(wakes, "logs", acks):
            self.observe(246, "c2", **dict(NO_FINDINGS, comments=[COMMENT, REVIEW]))
        st = self.state(246)
        self.assertEqual((st["last"]["acked"], prstate.unacked(st["last"])),
                         ([dict(REVIEW, reason="nothing to push")], [COMMENT]))
        first, again = self.wakes(246)
        self.assertIn("comment: rev: and add a test", again)
        self.assertNotIn("No issues found", again)

    def test_an_ack_pr_ack_refuses_answers_nothing(self):
        self.subscribe(241, 1, 2)
        st = self.acked(241, k=2, **NO_FINDINGS)
        self.assertEqual((st["last"]["flags"], st["last"]["acked"], "acks" in st, "ready" in st),
                         (["pr-comments"], [], False, False))


class AckRuleTests(unittest.TestCase):
    """prstate's rule, as every surface derives a state: the loop's read, cos board --live and cos pr."""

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
                           ([self.row("aaaaaaa1/x//")] * 20, both)):  # ack keeps the last 20: one trimmed is gone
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
        doc = {"acks": [self.row(prstate.derive(facts, {}, 0)["wake_key"])]}
        for o, flags in ((doc, []), ({}, ["pr-comments"]), (None, ["pr-comments"])):
            self.assertEqual(prstate.derive(facts, prstate.object_prior(o), 0)["flags"], flags)


class StoreTests(Wakes, unittest.TestCase):
    """The file: one write at a time, an error that names the file, and one pass at a time."""

    def test_a_write_that_raises_writes_nothing(self):
        self.subscribe(601, 1)
        before = self.state(601)
        with self.assertRaises(RuntimeError):
            with wakes.write() as tx:
                tx.put("PR", URL.format(601), {})
                raise RuntimeError("mid-write")
        self.assertEqual(self.state(601), before)

    def test_a_file_that_is_no_database_raises_an_error_naming_it(self):
        path = self.dir / "state" / "wakes.db"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"not a database, " * 100)
        with self.assertRaisesRegex(wakes.Error, f"^{path}: file is not a database"):
            wakes.read()

    def test_a_read_of_a_file_a_first_create_left_empty_writes_nothing_and_the_next_writer_makes_its_shape(self):
        path = self.dir / "state" / "wakes.db"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"")
        self.assertEqual(wakes.read(), {})
        self.assertEqual(path.stat().st_size, 0)
        self.subscribe(605, 1)
        self.assertEqual([s["conv"] for s in self.state(605)["subscribers"]], [conv(605, 1)])

    def test_a_pass_over_idle_prs_decodes_each_doc_a_few_times_not_each_doc_for_each_step(self):
        for n in range(700, 750):
            wakes.subscribe(URL.format(n), sub(n, 1), now=self.t)
        with mock.patch.object(wakes.json, "loads", wraps=json.loads) as loads:
            self.run_pass()
        self.assertLess(loads.call_count, 10 * 50)

    def test_a_second_pass_while_one_runs_does_nothing(self):
        self.subscribe(602, 1)
        got = []
        self.fx.during = lambda r: got.append(wakes.tick(self.clock, self.fx, lambda keys: (
            {k: pr_facts(602, sha="bbbbbbb2") for k in keys}, {})))
        self.observe(602)
        self.assertEqual(got, [False])
        self.assertEqual(len(self.sends(602)), 1)

    def test_a_tick_reads_each_due_key_once_and_a_failed_read_moves_its_due_on(self):
        self.subscribe(603, 1)
        self.subscribe(604, 1)
        self.put(604, lambda st: st.update(due=self.t + 60))
        asked = []

        def github(keys):
            asked.append(keys)
            return dict.fromkeys(keys), dict.fromkeys(keys, "gh timed out after 60 s")
        self.assertTrue(wakes.tick(self.clock, self.fx, github))
        self.assertEqual(asked, [[URL.format(603)]])
        self.assertEqual((self.state(603)["due"], "last" in self.state(603)), (self.t + wakes.POLL, False))
        self.assertTrue(wakes.tick(self.clock, self.fx, lambda keys: ({k: pr_facts(603) for k in keys}, {})))
        self.assertEqual(asked, [[URL.format(603)]], "not due again")
        self.t += wakes.POLL
        self.assertTrue(wakes.tick(self.clock, self.fx, lambda keys: ({k: pr_facts(603) for k in keys}, {})))
        self.assertEqual(self.state(603)["last"]["flags"], ["ci-failed"])
        self.assertEqual(json.loads(json.dumps(self.state(603)))["owner"], conv(603, 1))


if __name__ == "__main__":
    unittest.main()
