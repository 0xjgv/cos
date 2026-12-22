import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_rules import Ruled  # noqa: E402
from wake_harness import URL, Wakes, conv  # noqa: E402

import prstate  # noqa: E402
import rules  # noqa: E402
import wakes  # noqa: E402

HELD = "4 bot review rounds, lead not woken"


def at(minute):
    return f"2026-01-01T{minute // 60:02}:{minute % 60:02}:00Z"


def said(login, minute, body="", kind="Bot", **more):
    """A comment or review by login, its id naming both; more holds a review's state."""
    return {"id": f"{login}-{minute}", "author": {"__typename": kind, "login": login}, "body": body, "createdAt": at(minute),
            "submittedAt": at(minute), "url": f"u{minute}", "state": "COMMENTED", **more}


def thread(login, head, minute, kind="Bot", resolved=False, replies=()):
    opened = dict(said(login, minute, "off by one", kind), originalCommit={"oid": f"h{head}"})
    return {"id": f"T{minute}", "isResolved": resolved, "path": "a.py", "line": 3, "comments": {"nodes": [opened]},
            "replies": {"nodes": [opened, *replies]}}


def node(n, head, threads=(), comments=(), reviews=(), failed=(), **more):
    """PR n's GraphQL node at head h<head>, committed at minute head * 10, green but for the failed checks."""
    checks = [{"name": c, "conclusion": "FAILURE", "detailsUrl": f"ci/{c}/{head}"} for c in failed]
    return {"state": "OPEN", "number": n, "url": URL.format(n), "title": "t", "headRefName": "feat", "headRefOid": f"h{head}",
            "headRepository": {"nameWithOwner": "o/r"}, "baseRefName": "main", "baseRefOid": "b", "mergeable": "MERGEABLE",
            "author": {"__typename": "User", "login": "lead"}, "reviewThreads": {"nodes": list(threads)},
            "comments": {"nodes": list(comments)}, "reviews": {"nodes": list(reviews)},
            "commits": {"nodes": [{"commit": {"committedDate": at(head * 10), "statusCheckRollup": {
                "state": "FAILURE" if failed else "SUCCESS", "contexts": {"nodes": [
                    {"name": "unit", "conclusion": "SUCCESS"}, *checks]}}}}]}, **more}


def loop(n, last, **more):
    """PR n once bot opened a thread on each head up to last, five minutes after its commit, and the lead resolved all
    but the last head's."""
    threads = [thread("bot", h, h * 10 + 5, resolved=h < last) for h in range(1, last + 1)]
    return node(n, last, [*threads, *more.pop("threads", ())], **more)


def derived(pr):
    return prstate.derive(prstate.github_facts(pr), {}, time.time())


class CountTests(unittest.TestCase):
    """What counts as a round, and what starts the count over."""

    def rounds(self, pr):
        return (derived(pr).get("capped") or {}).get("rounds")

    def test_the_fourth_head_a_bot_opened_a_thread_on_caps_the_pr(self):
        self.assertEqual([self.rounds(loop(1, h)) for h in range(1, 7)], [None, None, None, 4, 5, 6])

    def test_the_threads_of_one_head_are_one_round_whoever_opened_them(self):
        more = [thread(who, 3, m) for who, m in (("bot", 36), ("bot", 37), ("other-bot", 38))]
        self.assertIsNone(self.rounds(loop(1, 3, threads=more)))

    def test_a_review_that_opens_no_thread_is_no_round(self):
        clean = [said("bot", h * 10 + 5, "No issues found") for h in (1, 2, 3)]
        self.assertIsNone(self.rounds(node(1, 4, [thread("bot", 4, 45)], reviews=clean)))

    def test_a_persons_word_starts_the_count_over_and_the_authors_or_a_bots_does_not(self):
        def person(m, **more):
            return said("ann", m, kind="User", **more)
        for name, resets, more in (
                ("a comment", True, {"comments": [person(27, body="keep going")]}),
                ("an approval with no text", True, {"reviews": [person(27, state="APPROVED")]}),
                ("a reply in a thread, a review of its own", True, {"reviews": [person(27)]}),
                ("a thread the author opened", True, {"threads": [thread("lead", 2, 27, "User", resolved=True)]}),
                ("a deleted account's comment", True, {"comments": [dict(person(27), author=None)]}),
                ("the author's comment, its lead's", False, {"comments": [said("lead", 27, "fixed", "User")]}),
                ("the author's reply, its lead's", False, {"reviews": [said("lead", 27, kind="User")]}),
                ("another bot's comment", False, {"comments": [said("other-bot", 27, "coverage 90%")]}),
                ("a comment before the first round", False, {"comments": [person(9, body="go")]})):
            with self.subTest(name):
                self.assertEqual([self.rounds(loop(1, h, **more)) for h in (4, 5, 6)],
                                 [None, None, 4] if resets else [4, 5, 6])

    def test_a_persons_review_counts_though_the_lead_answered_thirty_threads_since(self):
        replies = [said("lead", 28, kind="User") for _ in range(30)]
        self.assertIsNone(self.rounds(loop(1, 4, reviews=[said("ann", 27, kind="User"), *replies])))

    def test_the_query_asks_for_what_the_count_reads(self):
        for asked in ("comments(last:100)", "reviews(last:100)", "createdAt originalCommit{oid}",
                      "comments(first:1){nodes{author{__typename login}", "comments(last:5){nodes{id author{__typename login}"):
            self.assertIn(asked, prstate.FRAGMENT)

    def test_the_deeper_read_shows_no_comment_older_than_the_last_five(self):
        old = [said("bot", 42, "one bug"), *(said("lead", m, kind="User") for m in range(43, 48))]
        self.assertEqual(derived(node(1, 4, reviews=old))["comments"], [])


class WakeTests(Wakes, unittest.TestCase):
    """What a capped PR's lead is woken for: all but what bots opened."""

    def read(self, n, pr, times=2):
        for _ in range(times):
            self.run_pass({URL.format(n): prstate.github_facts(pr)})

    def headers(self, n):
        return [e.split("\n")[0].split(" ")[3] for e in self.sends(n)]

    def capped(self, n):
        """PR n, its lead woken for three rounds and not for the fourth."""
        self.subscribe(n, 1)
        for h in range(1, 5):
            self.read(n, loop(n, h))
        self.assertEqual((self.headers(n), self.state(n)["last"]["capped"]["rounds"]), (["review-threads"] * 3, 4))

    def test_three_rounds_wake_the_lead_and_later_ones_do_not(self):
        self.capped(1)
        for h in (5, 6):
            self.read(1, loop(1, h))
        self.later(3601)
        doc = self.state(1)
        self.assertEqual((len(self.sends(1)), {"pending", "missed", "settle"} & set(doc), self.popups(1)), (3, set(), []))
        self.assertEqual(self.statuses(1), [("1", "active", None)], "no ack timer marks the lead offline")

    def test_each_other_kind_of_event_wakes_the_lead_of_a_capped_pr(self):
        def person(m, body="", **more):
            return said("ann", m, body, "User", **more)
        reply = person(47, "agreed")
        answered = [thread("bot", h, h * 10 + 5, resolved=h < 4, replies=[reply] if h == 4 else ()) for h in range(1, 5)]
        for n, (name, pr, wake, part) in enumerate((
                ("a person's comment", lambda n: loop(n, 4, comments=[person(47, "stop here")]),
                 "review-threads+pr-comments", "comment: ann: stop here"),
                ("a person's review", lambda n: loop(n, 4, reviews=[person(47, "one bug left")]),
                 "review-threads+pr-comments", "review: ann: one bug left"),
                ("a person's thread", lambda n: loop(n, 4, threads=[thread("ann", 4, 47, "User")], reviews=[person(47)]),
                 "review-threads", "ann: off by one"),
                ("a person's answer in the bot's thread", lambda n: node(n, 4, answered, reviews=[person(47)]),
                 "review-threads", "latest ann: agreed"),
                ("the author's own thread", lambda n: loop(n, 4, threads=[thread("lead", 4, 47, "User")]),
                 "review-threads", "lead: off by one"),
                ("an approval", lambda n: loop(n, 4, reviews=[person(47, state="APPROVED")]), "review-threads", "bot: off by one"),
                ("a failed check", lambda n: loop(n, 4, failed=["unit2"]), "ci-failed", "failed: unit2"),
                ("a conflict", lambda n: loop(n, 4, mergeable="CONFLICTING"), "conflict", "conflict: feat conflicts"),
                ("changes requested", lambda n: loop(n, 4, reviewDecision="CHANGES_REQUESTED"), "changes-requested",
                 "review: CHANGES_REQUESTED")), 10):
            with self.subTest(name):
                self.capped(n)
                self.read(n, pr(n))
                self.assertEqual(self.headers(n)[3:], [wake])
                self.assertIn(part, self.sends(n)[-1])
                self.assertEqual("bot: off by one" in self.sends(n)[-1], wake.startswith("review-threads"),
                                 "a wake for another kind names no thread the cap holds")
                self.assertTrue(self.ack(n, 1)["acked"])

    def test_the_end_of_a_capped_pr_is_told(self):
        self.capped(30)
        self.read(30, loop(30, 4, state="MERGED"))
        self.assertIn(f"cos: {URL.format(30)} merged; nothing more comes.", self.sends(30)[-1])
        self.assertNotIn("capped", self.state(30)["last"])

    def test_a_persons_thread_left_open_before_the_rounds_still_wakes_at_each_head(self):
        self.subscribe(31, 1)
        old = {"threads": [thread("ann", 0, 1, "User")], "reviews": [said("ann", 1, kind="User")]}
        for h in range(1, 6):
            self.read(31, loop(31, h, **old))
        self.assertEqual(self.headers(31), ["review-threads"] * 5)
        self.assertEqual(["bot: off by one" in e for e in self.sends(31)], [True] * 3 + [False] * 2)
        self.assertIn("ann: off by one", self.sends(31)[-1])

    def test_a_bots_review_text_waits_beside_its_threads_and_wakes_once_none_is_open(self):
        self.subscribe(32, 1)
        for h in range(1, 5):
            self.read(32, loop(32, h, reviews=[said("bot", h * 10 + 6, "1 issue found")]))
        self.assertEqual(self.headers(32), ["review-threads+pr-comments"] * 3)
        clean = [thread("bot", h, h * 10 + 5, resolved=True) for h in range(1, 5)]
        self.read(32, node(32, 5, clean, reviews=[said("bot", 56, "No issues found")]))
        self.assertEqual(self.headers(32)[3:], ["pr-comments"], "the lead acks a clean review, so the PR reads ready")
        self.ack(32, 1)
        self.read(32, node(32, 5, clean, reviews=[said("bot", 56, "No issues found")]))
        self.assertTrue(self.state(32)["last"]["ready"])

    def test_a_wake_the_lead_holds_ends_with_no_timer_and_a_persons_word_brings_the_next(self):
        self.subscribe(33, 1)
        for h in (1, 2, 3):
            self.read(33, loop(33, h))
        opened = [thread("bot", h, h * 10 + 5, resolved=h < 3) for h in (1, 2, 3)]
        self.read(33, node(33, 4, opened))  # pushed with a thread still open: the lead's again, and it holds the wake
        self.assertEqual(self.state(33)["pending"]["to"], conv(33, 1))
        self.read(33, loop(33, 4))
        self.later(601)
        self.assertEqual((self.statuses(33), len(self.sends(33))), ([("1", "active", None)], 4))
        self.read(33, loop(33, 4, comments=[said("ann", 47, "go on", "User")]))
        self.assertEqual(self.headers(33)[4:], ["review-threads+pr-comments"])

    def test_a_kinds_rule_on_what_the_cap_holds_sends_the_rest_no_second_time(self):
        self.capped(35)
        self.read(35, loop(35, 4, mergeable="CONFLICTING"))
        self.ack(35, 1)
        for value in ("-review-threads", None):
            with wakes.editing(*rules.ROW) as table:
                rules.put(table, "o/r#35", "kinds", {"value": value, "expires": None} if value else None, self.t)
            self.read(35, loop(35, 4, mergeable="CONFLICTING"))
        self.assertEqual(self.headers(35)[3:], ["conflict"])

    def test_a_session_that_resumes_is_shown_nothing_the_cap_holds(self):
        self.capped(34)
        self.session(34, 1, False)
        self.live(34, 1)
        self.assertEqual(self.session(34, 1, True), [])


class NamedTests(Ruled, unittest.TestCase):
    """An account GitHub types as a user, counted as a bot by a bots rule."""

    def loop(self, n, last, **more):
        opened = [thread("Scan-Bot", h, h * 10 + 5, "User", resolved=h < last) for h in range(1, last + 1)]
        reviews = [said("Scan-Bot", h * 10 + 6, "1 issue found", "User") for h in range(1, last + 1)]
        return node(n, last, [*opened, *more.pop("threads", ())], reviews=[*reviews, *more.pop("reviews", ())], **more)

    def rounds(self, n, last, **more):
        for h in range(1, last + 1):
            for _ in range(2):
                self.run_pass({URL.format(n): prstate.github_facts(self.loop(n, h, **more))})
        return len(self.sends(n))

    def test_its_rounds_wake_the_lead_without_a_rule_and_stop_after_three_with_one(self):
        self.set("o/r#2", "bots", "other-bot,scan-bot")
        for n, sent in ((1, 5), (2, 3)):
            self.subscribe(n, 1)
            self.assertEqual(self.rounds(n, 5), sent)
        self.assertEqual((self.state(1)["last"].get("capped"), self.state(2)["last"]["capped"]["rounds"]), (None, 5))

    def test_a_rule_holds_from_the_next_read_and_its_removal_sends_what_it_held(self):
        self.subscribe(3, 1)
        self.assertEqual(self.rounds(3, 4), 4)
        self.set("*", "bots", "SCAN-BOT")
        for h, sent in ((5, 4), (6, 4)):
            for _ in range(2):
                self.run_pass({URL.format(3): prstate.github_facts(self.loop(3, h))})
            self.assertEqual(len(self.sends(3)), sent)
        self.set("*", "bots")
        for _ in range(2):
            self.run_pass({URL.format(3): prstate.github_facts(self.loop(3, 6))})
        self.assertEqual(len(self.sends(3)), 5)

    def test_a_person_still_starts_the_count_over_and_wakes_the_lead(self):
        self.set("o/*", "bots", "scan-bot")
        self.subscribe(4, 1)
        self.assertEqual(self.rounds(4, 4), 3)
        for _ in range(2):
            self.run_pass({URL.format(4): prstate.github_facts(self.loop(4, 4, reviews=[said("ann", 47, "go on", "User")]))})
        self.assertIn("review: ann: go on", self.sends(4)[-1])
        self.assertEqual(len(self.sends(4)), 4)


class ShownTests(unittest.TestCase):
    """Where a capped PR says so."""

    def test_the_board_lists_it_under_needs_the_human_and_never_as_ready(self):
        s = derived(loop(1, 4))
        self.assertEqual((s["flags"], s["ready"], s["next"]), (["review-threads"], False, HELD))
        task = {"id": "t", "lead": "t", "state": "review", "fields": {"pr": s["url"], "branch": "feat"}}
        _, groups, _ = prstate.board_rows({"t": s}, "t", [[task, "-", "none"]])
        [(name, line)] = [(g, line) for g, rows in groups.items() for _, line in rows]
        self.assertEqual((name, line.endswith(f"next: {HELD}")), ("needs the human", True), line)

    def test_a_capped_pr_whose_lead_has_other_work_reads_lead_fixing(self):
        self.assertEqual(derived(loop(1, 4, mergeable="CONFLICTING"))["next"], "lead fixing")

    def test_cos_pr_says_why_the_lead_is_not_woken_and_still_lists_the_threads(self):
        shown = prstate.show(derived(loop(1, 4)), None).splitlines()
        self.assertIn(f"{HELD} for more until someone but the PR's author reviews or comments, or a person opens a thread",
                      shown)
        self.assertIn("  a.py:3 bot: off by one u45", shown)
        self.assertNotIn(HELD, prstate.show(derived(loop(1, 3)), None))

    def test_a_read_an_earlier_build_stored_shows_and_wakes_as_it_did(self):
        s = {k: v for k, v in derived(loop(1, 3)).items() if k not in ("feedback", "capped")}
        self.assertIs(prstate.only(s, set()), s)
        self.assertFalse(wakes.waits({"last": s}, s["wake_key"], set()))


if __name__ == "__main__":
    unittest.main()
