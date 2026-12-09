import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wake_harness import URL, Wakes, conv, pr_facts, sub  # noqa: E402

import prstate  # noqa: E402
import wakes  # noqa: E402

COMPARE = "https://github.com/o/r/compare/main...feat#cos-x/t"


class SubscribeTests(Wakes, unittest.TestCase):
    """The subscriptions a hook or the CLI writes: a PR's entries, a branch's pushes, and the keys a pass reads."""

    def subs(self, n):
        return self.state(n).get("subscribers", [])

    def asked(self):
        """The keys one tick asks GitHub for (each read back with no flags)."""
        asked = []
        self.assertTrue(wakes.tick(self.clock, self.fx, lambda keys: asked.append(sorted(keys)) or ({
            k: pr_facts(int(k.rsplit("/", 1)[1]), url=k, flags=()) if "/pull/" in k else None for k in keys}, {})))
        return asked

    def test_the_harness_fakes_everything_a_pass_reaches(self):
        with self.assertRaisesRegex(AssertionError, "reached the real outside"):
            wakes.tick(self.clock)
        self.assertFalse(Path(os.environ["COS_GH_BIN"]).exists())
        self.assertEqual(prstate.states([URL.format(1)], timeout=10), {URL.format(1): None})

    def test_subscribe_appends_and_tells_the_poller(self):
        for k in (1, 2):
            wakes.subscribe(URL.format(1), sub(1, k), now=self.t)
        got = self.subs(1)
        self.assertEqual([(s["conv"], s["status"], s["via"], s["address"]) for s in got],
                         [(conv(1, 1), "active", "watch", "a1/s1"), (conv(1, 2), "active", "watch", "a1/s2")])
        self.assertRegex(got[0]["since"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        self.assertEqual(self.asked(), [[URL.format(1)]], "the next pass reads it")

    def test_a_new_key_for_the_same_conv_dedupes(self):
        wakes.subscribe(URL.format(3), sub(3, 1), now=self.t)
        before = self.state(3)
        self.assertEqual(wakes.subscribe(URL.format(3), sub(3, 1), now=self.t), {"changed": False})
        self.assertEqual(self.state(3), before)
        wakes.subscribe(URL.format(3), sub(3, 1, address="me/moved", worktree=""), now=self.t)
        self.assertEqual([(s["address"], s["worktree"]) for s in self.subs(3)], [("me/moved", "/w/3/1")])

    def test_take_moves_to_the_front_and_owns(self):
        for k in (1, 2, 3):
            wakes.subscribe(URL.format(4), sub(4, k), now=self.t)
        wakes.subscribe(URL.format(4), sub(4, 3), take=True, now=self.t)
        self.assertEqual([s["conv"][-1] for s in self.subs(4)], ["3", "1", "2"])
        self.assertEqual(self.state(4)["owner"], conv(4, 3))
        self.assertEqual(wakes.subscribe(URL.format(4), sub(4, 3), take=True, now=self.t), {"changed": False})
        wakes.subscribe(URL.format(41), sub(41, 1), now=self.t)
        self.assertEqual(wakes.subscribe(URL.format(41), sub(41, 1), take=True, now=self.t), {"changed": True})
        self.assertEqual(self.state(41)["owner"], conv(41, 1))

    def test_decline_one_stays_declined_until_a_take(self):
        wakes.subscribe(URL.format(5), sub(5, 1), now=self.t)
        wakes.subscribe(URL.format(5), sub(5, 2), take=True, now=self.t)
        self.assertEqual(wakes.decline(URL.format(5), conv(5, 2), now=self.t), {"changed": True})
        self.assertEqual([(s["conv"][-1], s["status"]) for s in self.subs(5)], [("2", "declined"), ("1", "active")])
        self.assertNotIn("owner", self.state(5))
        wakes.subscribe(URL.format(5), sub(5, 2, address="me/back"), now=self.t)
        self.assertEqual([(s["status"], s["address"]) for s in self.subs(5)][0], ("declined", "me/back"))
        wakes.subscribe(URL.format(5), sub(5, 2), take=True, now=self.t)
        self.assertEqual([(s["conv"][-1], s["status"]) for s in self.subs(5)], [("2", "active"), ("1", "active")])

    def test_decline_everyone_and_a_stranger(self):
        for k in (1, 2):
            wakes.subscribe(URL.format(6), sub(6, k), now=self.t)
        wakes.decline(URL.format(6), conv(6, 9), now=self.t)
        self.assertEqual([(s["conv"][-1], s["status"], s["via"]) for s in self.subs(6)][-1], ("9", "declined", "unwatch"))
        wakes.decline(URL.format(6), None, now=self.t)
        self.assertEqual({s["status"] for s in self.subs(6)}, {"declined"})
        wakes.subscribe(URL.format(6), sub(6, 9), now=self.t)
        self.assertEqual(self.subs(6)[-1]["status"], "declined")

    def test_a_pr_subscriber_keeps_its_newest_push(self):
        for push, newest in (({"sha": "b", "at": 2}, "b"), ({"sha": "a", "at": 1}, "b"), ({"sha": "c", "at": 3}, "c")):
            wakes.subscribe(URL.format(7), sub(7, 1, push=push), now=self.t)
            self.assertEqual(self.subs(7)[0]["push"]["sha"], newest)

    def test_bad_input_raises_and_writes_nothing(self):
        for key, entry in ((URL.format(8) + "/", sub(8, 1)), (COMPARE, sub(8, 1)), (URL.format(8), {"conv": "nobody"}),
                           (URL.format(8), sub(8, 1, push={"sha": "a"})), (URL.format(8), sub(8, 1, address={"x": 1})),
                           (URL.format(8), sub(8, 1, via=2))):
            with self.subTest(key=key, entry=entry), self.assertRaises(ValueError):
                wakes.subscribe(key, entry, now=self.t)
        with self.assertRaises(ValueError):
            wakes.decline(URL.format(8), "nobody", now=self.t)
        self.assertEqual(wakes.read(), {})

    def test_branch_counts_each_push_once_per_subscriber(self):
        def push(k, at, sha, **more):
            return wakes.push("o/r", "feat", sub(1, k, via="push", push={"sha": sha, "at": at}, **more), now=self.t)
        self.assertEqual(push(1, 100, "abc"), {"changed": True})
        self.assertEqual(push(1, 100, "abc", address="me/moved"), {"changed": False})
        self.assertEqual(push(1, 50, "old"), {"changed": False})
        push(2, 200, "def")
        got = wakes.read()[("Branch", "o/r feat")]["subscribers"]
        self.assertEqual([(s["conv"][-1], s["push"], s["address"]) for s in got],
                         [("1", {"sha": "abc", "at": 100}, "a1/s1"), ("2", {"sha": "def", "at": 200}, "a1/s2")])
        push(1, 300, "new")
        self.assertEqual(wakes.read()[("Branch", "o/r feat")]["subscribers"][0]["push"], {"sha": "new", "at": 300})
        self.assertEqual(self.asked(), [["https://github.com/o/r/tree/feat"]], "the next pass reads its tree")
        with self.assertRaises(ValueError):
            wakes.push("o/r", "feat", sub(1, 3), now=self.t)
        with self.assertRaises(ValueError):
            wakes.push("O/r", "feat", sub(1, 3, push={"sha": "abc", "at": 100}), now=self.t)

    def test_each_polled_key_is_read_once_and_a_bad_key_is_refused(self):
        a, tree = "https://github.com/p/r/pull/1", "https://github.com/p/r/tree/feat/x"
        push = {"sha": "s1", "at": int(self.t)}
        for _ in range(2):
            wakes.push("p/r", "feat/x", sub(1, 1, via="push", push=push), now=self.t)
            wakes.subscribe(a, sub(1, 2), now=self.t)
        self.assertEqual(self.asked(), [[a, tree]])
        for _ in range(2):  # the second read, its end notice told since the first, takes the PR out of the reads
            self.t += wakes.POLL
            self.assertTrue(wakes.tick(self.clock, self.fx, lambda keys: ({
                k: pr_facts(1, url=a, state="MERGED", flags=()) if k == a else None for k in keys}, {})))
        self.t += wakes.POLL
        self.assertEqual(self.asked(), [[tree]], "an ended PR leaves the reads")
        before = wakes.read()
        for bad in ("a", "https://github.com/P/r/pull/1/", COMPARE, None):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                wakes.subscribe(bad, sub(1, 3), now=self.t)
        for repo, branch in (("p/r", ""), ("p", "feat"), ("P/r", "feat")):
            with self.subTest(repo=repo, branch=branch), self.assertRaises(ValueError):
                wakes.push(repo, branch, sub(1, 3, push=push), now=self.t)
        self.assertEqual(wakes.read(), before)


if __name__ == "__main__":
    unittest.main()
