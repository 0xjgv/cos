import io
import json
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cos" / "bin"))
import change  # noqa: E402
import keys  # noqa: E402
import prstate  # noqa: E402

PR = "https://github.com/o/r.js/pull/12"
COMPARE = "https://github.com/0xjgv/cos/compare/main...feat/direct-land#cos-cos/cos-direct-land"
T = 1767225600  # 2026-01-01T00:00:00Z
NO_CHECKS = {"commits": {"nodes": [{"commit": {"committedDate": "2026-01-01T01:00:00Z", "statusCheckRollup": None}}]}}
BILLING = {"commits": {"nodes": [{"commit": {"statusCheckRollup": {"state": "FAILURE", "contexts": {"nodes": [
    {"name": "scan", "conclusion": "FAILURE", "annotations": {"nodes": [{"message": prstate.BILLING}]}}]}}}}]}}


def node(**more):
    """A GraphQL PR node: open, mergeable, approved and green at head s1 on base b1."""
    pr = {"state": "OPEN", "number": 1, "url": "https://github.com/o/r/pull/1", "headRefOid": "s1",
          "baseRefOid": "b1", "baseRef": {"target": {"oid": "b1"}}, "mergeable": "MERGEABLE",
          "reviewDecision": "APPROVED", "author": {"login": "lead"},
          "commits": {"nodes": [{"commit": {"committedDate": "2026-01-01T01:00:00Z", "statusCheckRollup": {
              "state": "SUCCESS", "contexts": {"nodes": [{"name": "unit", "conclusion": "SUCCESS"}]}}}}]}}
    return {**pr, **more}


def derive(pr, prior=None, now=T):
    return prstate.derive(prstate.github_facts(pr), prior or {}, now)


def at(t):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))


class ChangeKey(unittest.TestCase):
    """keys.change_key and change_ref, the one parser of a change's key."""

    def test_a_pr_url_in_each_spelling_a_reader_takes_has_one_key(self):
        for url in (PR, "https://github.com/O/R.js/pull/12", "HTTPS://GITHUB.COM/o/r.js/PULL/12", PR + "/",
                    PR + "?w=1", PR + "#issuecomment-1", PR + "#https://github.com/x/y/pull/3", PR + "/files",
                    PR + "/files#diff-1", PR + "/commits/abc?x=1", "https://github.com/o/r.js/pull/012",
                    "https://github.com/o/r.js/pull/" + "0" * 18 + "12"):
            with self.subTest(url):
                self.assertEqual(keys.change_key(url), PR)
                self.assertEqual(keys.change_ref(url), ("pr", ("o", "r.js", 12)))
        # Keys an earlier build's parser took, which a delayed Owner.reap or a stored when term may still carry.
        for url, key in (("https://github.com/Some_Org-1/R/pull/9999999999", "https://github.com/some_org-1/r/pull/9999999999"),
                         ("https://github.com/o.x/r/pull/1", "https://github.com/o.x/r/pull/1"),
                         ("https://github.com/o/r/pull/" + "9" * 20, "https://github.com/o/r/pull/" + "9" * 20),
                         ("https://github.com/o/r/pull/00000000001", "https://github.com/o/r/pull/1")):
            with self.subTest(url):
                self.assertEqual(keys.change_key(url), key)

    def test_strict_takes_a_pr_url_exactly_as_github_writes_one_and_a_compare_key(self):
        self.assertEqual(keys.change_ref("https://github.com/O-1/R.js/pull/12", strict=True), ("pr", ("o-1", "r.js", 12)))
        self.assertEqual(keys.change_ref(COMPARE, strict=True), keys.change_ref(COMPARE))
        for url in ("HTTPS://GITHUB.COM/o/r.js/PULL/12", PR + "/", PR + "?w=1", PR + "#https://github.com/x/y/pull/3",
                    PR + "/files", "https://github.com/o/r.js/pull/012", "https://github.com/o_x/r/pull/1",
                    "https://github.com/o.x/r/pull/1", "https://github.com/o/../pull/1", "https://github.com/o/r/pull/0",
                    "https://github.com/o/r/pull/12345678901", None, COMPARE.split("#")[0]):
            with self.subTest(url):
                self.assertIsNone(keys.change_ref(url, strict=True))

    def test_a_compare_key_is_its_own_canonical_form_with_its_parts(self):
        self.assertEqual(keys.change_key(COMPARE), COMPARE)
        self.assertEqual(keys.change_ref(COMPARE),
                         ("compare", ("0xjgv", "cos", "main", "feat/direct-land", "cos-cos", "cos-direct-land")))
        branchy = "https://github.com/o/r/compare/release/1.2...Feat_X/a.b-c#cos-app.codex/t-1"
        self.assertEqual(keys.change_ref(branchy),
                         ("compare", ("o", "r", "release/1.2", "Feat_X/a.b-c", "cos-app.codex", "t-1")),
                         "base and branch keep their case; a ledger name may hold a dot")
        for ref in ("topic/sub.lockx", "a/b.c/d", "x/github.com/a/b/pull/3", "v1.2/rc_1-x"):
            with self.subTest(ref):
                self.assertEqual(keys.change_ref(COMPARE.replace("feat/direct-land", ref))[1][3], ref,
                                 "a nested ref git takes")

    def test_what_names_no_change_is_refused(self):
        for url in (None, 12, "", PR.replace("https", "http"), "github.com/o/r.js/pull/12", PR + " ",
                    "https://github.com/o/r/pull/0", "https://github.com/o/r/pull/" + "0" * 20,
                    "https://github.com/o/r/pull/" + "1" * 21, "https://github.com/o+x/r/pull/1",
                    "https://github.com/o/./pull/1", "https://github.com/o/../pull/1", "https://github.com/../r/pull/1",
                    "https://github.com/./r/pull/1", PR + "/../13", PR + "/./files", PR + "/%2E%2e/13",
                    "https://github.com/o/%2e%2e/pull/1",
                    "https://github.com/o/r/issues/7", "https://github.com/o/r/tree/main",
                    "https://gitlab.com/o/r/pull/1", "https://github.com/o/r/pull/1x",
                    # compare keys: canonical form alone, a fragment naming one ledger's task, refs from the strict set.
                    COMPARE.split("#")[0], COMPARE.replace("0xjgv", "0xJGV"), COMPARE.replace("/cos/", "/COS/"),
                    COMPARE + "/x", COMPARE.replace("#cos-cos/", "#"), COMPARE.replace("cos-direct-land", "Cos-x"),
                    COMPARE.replace("cos-direct-land", "a" * 64), COMPARE.replace("#cos-cos", "#.cos"),
                    COMPARE.replace("main...", "ma..in..."), COMPARE.replace("...feat/", "...feat//"),
                    COMPARE.replace("...feat/direct-land", "...feat/direct-land/"),
                    COMPARE.replace("...feat/direct-land", "....feat"),
                    COMPARE.replace("main...", "/main..."), COMPARE.replace("...feat", "...feat#2"),
                    COMPARE.replace("...feat", "...feat+x"), COMPARE.replace("...feat", "...feat@x"),
                    COMPARE.replace("main...", ""), COMPARE.replace("https://", "http://"),
                    "https://github.com/o/../compare/main...b#l/t", "https://github.com/o.x/r/compare/main...b#l/t",
                    # a ref git refuses: a part that is empty, starts with a dot or ends in .lock.
                    COMPARE.replace("feat/direct-land", "topic/./sub"), COMPARE.replace("feat/direct-land", "topic/.draft/sub"),
                    COMPARE.replace("feat/direct-land", "topic/archive.lock"), COMPARE.replace("main...", "main.lock...")):
            with self.subTest(url):
                self.assertIsNone(keys.change_ref(url))
                self.assertIsNone(keys.change_key(url))


class Facts(unittest.TestCase):
    """prstate.github_facts, the GitHub source of a change's facts: exactly FACTS, which PR 2's land source reuses."""

    def test_github_facts_returns_exactly_the_facts_contract(self):
        for pr in (node(), node(state="MERGED", **NO_CHECKS), {"headRefOid": "s1"}):
            with self.subTest(pr):
                self.assertEqual(sorted(prstate.github_facts(pr)), sorted(prstate.FACTS))
        self.assertIsNone(prstate.github_facts({"headRefOid": "s1"})["number"], "number may be None")
        facts = prstate.github_facts(node())
        self.assertEqual({k: derive(node())[k] for k in prstate.FACTS}, facts, "the state holds its facts by name")

    def test_base_oid_is_githubs_base_ref_oid_and_base_sha_the_bases_head(self):
        facts = prstate.github_facts(node(baseRef={"target": {"oid": "b2"}}))
        self.assertEqual((facts["base_sha"], facts["base_oid"]), ("b2", "b1"))

    def test_changes_on_head_is_one_boolean_from_the_latest_opinions_else_the_decision(self):
        def opinions(*oids):
            return {"nodes": [{"author": {"login": f"r{i}"}, "state": "CHANGES_REQUESTED", "commit": {"oid": oid}}
                              for i, oid in enumerate(oids)]}
        for more, want in (({"reviewDecision": "CHANGES_REQUESTED"}, True), ({}, False),
                           ({"reviewDecision": "CHANGES_REQUESTED", "latestOpinionatedReviews": opinions("s0")}, False),
                           ({"latestOpinionatedReviews": opinions("s0", "s1")}, True)):
            with self.subTest(more):
                facts = prstate.github_facts(node(**more))
                self.assertIs(facts["changes_on_head"], want)
                self.assertEqual("changes-requested" in derive(node(**more))["flags"], want)


class Derive(unittest.TestCase):
    """prstate.derive(facts, prior, now), the one derivation of a change's state, the no-checks grace inside it."""

    def test_no_checks_count_as_green_once_the_head_was_first_read_so_its_grace_ago(self):
        first = derive(node(**NO_CHECKS))
        self.assertEqual((first["no_checks_since"], first["ready"], first["next"]), (at(T), False, "no checks yet"))
        before = derive(node(**NO_CHECKS), first, T + prstate.NO_CHECKS_S - 1)
        self.assertEqual((before["no_checks_since"], before["ready"], before["next"]), (at(T), False, "no checks yet"))
        after = derive(node(**NO_CHECKS), before, T + prstate.NO_CHECKS_S)
        self.assertEqual((after["no_checks_since"], after["ready"], after["next"]), (at(T), True, "human merges"))
        pushed = derive(node(headRefOid="s2", **NO_CHECKS), after, T + 1000)
        self.assertEqual((pushed["no_checks_since"], pushed["ready"]), (at(T + 1000), False), "a new head waits again")
        checked = derive(node(), after, T + 1000)
        self.assertNotIn("no_checks_since", checked)
        self.assertEqual(derive(node(**NO_CHECKS), checked, T + 2000)["no_checks_since"], at(T + 2000),
                         "a read with checks between starts the wait over")

    def test_a_lifecycle_only_prior_with_no_sha_carries_nothing(self):
        prior = {"state": "OPEN", "read_at": at(T), "no_checks_since": at(T), "flags": ["conflict"],
                 "flags_since": at(T)}
        s = derive(node(mergeable="CONFLICTING", **NO_CHECKS), prior, T + 1000)
        self.assertEqual((s["no_checks_since"], s["flags_since"]), (at(T + 1000), at(T + 1000)))

    def test_only_checks_github_never_started_count_as_none(self):
        first = derive(node(**BILLING))
        self.assertEqual((first["checks"]["rollup"], first["flags"], first["next"]), ("BLOCKED", [], "CI blocked: billing"))
        self.assertTrue(derive(node(**BILLING), first, T + prstate.NO_CHECKS_S)["ready"])

    def test_the_grace_is_an_open_changes_alone(self):
        graced = derive(node(**NO_CHECKS), {"sha": "s1", "no_checks_since": at(T - 3600)})
        self.assertTrue(graced["ready"])
        for state in ("MERGED", "CLOSED"):
            with self.subTest(state):
                s = derive(node(state=state, **NO_CHECKS), graced)
                self.assertEqual((s["next"], s["ready"]), ("close", False))
                self.assertNotIn("no_checks_since", derive(node(state=state, **NO_CHECKS)), "no wait starts")

    def test_a_change_reopened_at_its_head_resumes_its_wait(self):
        waiting = derive(node(**NO_CHECKS))
        ready = derive(node(**NO_CHECKS), waiting, T + prstate.NO_CHECKS_S)
        closed = derive(node(state="CLOSED", **NO_CHECKS), ready, T + prstate.NO_CHECKS_S + 60)
        self.assertEqual((closed["no_checks_since"], closed["ready"]), (at(T), False), "kept, unsettled")
        reopened = derive(node(**NO_CHECKS), closed, T + prstate.NO_CHECKS_S + 120)
        self.assertEqual((reopened["no_checks_since"], reopened["ready"]), (at(T), True), "ready, as before it closed")
        moved = derive(node(state="CLOSED", headRefOid="s2", **NO_CHECKS), waiting, T + 60)
        self.assertNotIn("no_checks_since", moved, "a closed read of a new head keeps no wait")
        self.assertEqual(derive(node(**NO_CHECKS), moved, T + 200)["no_checks_since"], at(T + 200))
        checked = derive(node(), closed, T + 200)
        self.assertNotIn("no_checks_since", checked, "an open read with checks resets it")

    def test_facts_with_no_lifecycle_or_head_derive_no_state(self):
        for facts in (dict(prstate.github_facts(node()), state=None), dict(prstate.github_facts(node()), state="DRAFT"),
                      dict(prstate.github_facts(node()), sha=None)):
            with self.subTest(facts["state"]), self.assertRaises(ValueError):
                prstate.derive(facts, {}, T)

    def test_the_grace_changes_no_wake_key(self):
        for more, ready in (({}, True), ({"mergeable": "CONFLICTING"}, False),
                            ({"reviewThreads": {"nodes": [{"id": "T1", "path": "a.py"}]}}, False)):
            with self.subTest(more):
                waiting = derive(node(**NO_CHECKS, **more))
                graced = derive(node(**NO_CHECKS, **more), waiting, T + prstate.NO_CHECKS_S)
                self.assertEqual((waiting["ready"], graced["ready"]), (False, ready))
                self.assertEqual(graced["wake_key"], waiting["wake_key"])
                self.assertEqual(graced["wake_key"], prstate.wake_key(graced))

    def test_flags_since_holds_while_one_head_stays_flagged_and_starts_over_at_a_new_head_or_new_flags(self):
        first = derive(node(mergeable="CONFLICTING"), {}, 1000)
        self.assertEqual(first["flags_since"], at(1000), "first read")
        self.assertEqual(derive(node(mergeable="CONFLICTING"), first, 2000)["flags_since"], at(1000), "the same head")
        red = derive(node(mergeable="CONFLICTING", reviewDecision="CHANGES_REQUESTED"), first, 2000)
        self.assertEqual(red["flags_since"], at(1000), "more flags on the same head")
        pushed = derive(node(mergeable="CONFLICTING", headRefOid="s2"), first, 2000)
        self.assertEqual(pushed["flags_since"], at(2000), "a new head starts over")
        clean = derive(node(), first, 2000)
        self.assertNotIn("flags_since", clean, "no flags, none")
        self.assertEqual(derive(node(mergeable="CONFLICTING"), clean, 3000)["flags_since"], at(3000),
                         "flags that appear on a clean head")
        unkept = {k: v for k, v in first.items() if k != "flags_since"}
        self.assertEqual(derive(node(mergeable="CONFLICTING"), unkept, 3000)["flags_since"], at(3000),
                         "an earlier build's read: none kept")


class Read(unittest.TestCase):
    """change.read, the one live read: prstate.states' facts, then derive, given the same prior and clock as the PR
    object's observe derives with."""

    def gh(self, nodes):
        def gh(url, *args, **kwargs):
            self.timeouts.append(kwargs.get("timeout"))
            return json.dumps({"data": {"v": {"login": "me"}, **{f"p{i}": {"pullRequest": n} for i, n in enumerate(nodes)}}})
        self.timeouts = []
        return mock.patch.object(prstate, "gh", gh)

    def test_a_live_read_derives_as_the_pr_object_does_from_the_same_facts_prior_and_clock(self):
        url = "https://github.com/o/r/pull/1"
        for pr in (node(), node(**NO_CHECKS), node(mergeable="CONFLICTING", **NO_CHECKS), node(state="MERGED")):
            prior = derive(pr, {}, T)
            with self.subTest(pr), self.gh([pr]):
                live = change.read([url], {url: prior}, T + prstate.NO_CHECKS_S, timeout=30)[url]
                facts = prstate.states([url])[url]
            durable = prstate.derive(facts, prior, T + prstate.NO_CHECKS_S)  # as PR.observe calls it
            self.assertEqual({k: live[k] for k in ("flags", "ready", "next", "wake_key")},
                             {k: durable[k] for k in ("flags", "ready", "next", "wake_key")})
            self.assertEqual(self.timeouts, [30, 60])

    def test_a_partial_reply_keeps_each_pr_that_parsed(self):
        # GitHub's reply to a batch with errors: null for PR 2, and a node for PR 3 that github_facts cannot parse.
        urls = [f"https://github.com/o/r/pull/{n}" for n in (1, 2, 3)]
        with self.gh([node(), None, node(commits="bad")]), mock.patch("sys.stderr", new_callable=io.StringIO) as err:
            got = change.read(urls, now=T)
        self.assertEqual([s and s["sha"] for s in got.values()], ["s1", None, None])
        self.assertIn(f"prstate: {urls[2]}: AttributeError", err.getvalue())

    def test_a_key_with_no_source_and_a_failed_read_are_none(self):
        embedded = COMPARE.replace("feat/direct-land", "x/github.com/a/b/pull/3")
        with self.gh([]):
            self.assertEqual(change.read([COMPARE, embedded]), {COMPARE: None, embedded: None})
        self.assertEqual(self.timeouts, [], "a compare key has no source in PR 1, nor a PR URL inside its branch")
        with mock.patch.object(prstate, "gh", lambda *a, **k: None):
            self.assertEqual(change.read([PR]), {PR: None})

    def test_a_key_is_read_by_its_kind_as_a_whole(self):
        asked = []

        def gh(url, *args, **kwargs):
            asked.append({a.split("=", 1)[0]: a.split("=", 1)[1] for a in args[3::2] if not a.startswith("query=")})
            return json.dumps({"data": {"v": {"login": "me"}, "p0": {"pullRequest": node()}}})
        upper = "HTTPS://GITHUB.COM/O/R/PULL/1"
        tree = "https://github.com/o/r/tree/x/github.com/a/b/pull/3"
        with mock.patch.object(prstate, "gh", gh):
            self.assertEqual(change.read([upper], now=T)[upper]["sha"], "s1")
            prstate.states([tree])
        self.assertEqual(asked, [{"o0": "o", "r0": "r", "n0": "1"}, {"o0": "o", "r0": "r", "h0": "x/github.com/a/b/pull/3"}],
                         "a PR URL in any case is read; a tree URL is its branch's, whatever the branch holds")

    def test_facts_that_derive_no_state_read_none_and_keep_the_others(self):
        urls = [f"https://github.com/o/r/pull/{n}" for n in (1, 2)]
        with self.gh([{"headRefOid": "s9"}, node()]), mock.patch("sys.stderr", new_callable=io.StringIO) as err:
            got = change.read(urls, now=T)
        self.assertEqual([s and s["sha"] for s in got.values()], [None, "s1"])
        self.assertIn(f"change: {urls[0]}: ValueError", err.getvalue())

    def test_the_default_clock_is_read_once_the_facts_are(self):
        clock = [T]

        def gh(url, *args, **kwargs):
            clock[0] = T + prstate.NO_CHECKS_S  # the read took until the wait was over
            return json.dumps({"data": {"v": {"login": "me"}, "p0": {"pullRequest": node(**NO_CHECKS)}}})
        prior = derive(node(**NO_CHECKS), {}, T - 1)
        with mock.patch.object(prstate, "gh", gh), mock.patch.object(change.time, "time", lambda: clock[0]):
            self.assertTrue(change.read([PR], {PR: prior})[PR]["ready"])
        with mock.patch.object(prstate, "gh", gh):
            self.assertFalse(change.read([PR], {PR: prior}, now=T)[PR]["ready"], "an explicit now is kept")

    def test_the_cli_fails_an_unread_key_with_one_stderr_line(self):
        # A read state prints as JSON: cos-close.sh and cos-evidence.sh run it against a stub gh.
        for key, why in ((COMPARE, f"change: {COMPARE} is a compare key; nothing reads one yet"),
                         ("7", "change: 7 is no change key")):
            got = subprocess.run(["python3", change.__file__, "read", key], capture_output=True, text=True, timeout=60)
            self.assertEqual((got.returncode, got.stdout, got.stderr), (1, "", why + "\n"))

    def test_the_cli_prints_a_urls_change_key(self):
        for url, out in (("https://github.com/O/R/pull/7/files", (0, "https://github.com/o/r/pull/7\n", "")),
                         (COMPARE, (0, COMPARE + "\n", "")), ("7", (1, "", "change: 7 is no change key\n"))):
            got = subprocess.run(["python3", change.__file__, "key", url], capture_output=True, text=True, timeout=60)
            self.assertEqual((got.returncode, got.stdout, got.stderr), out)


if __name__ == "__main__":
    unittest.main()
