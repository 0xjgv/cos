import fcntl
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cos" / "bin"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import change  # noqa: E402
import keys  # noqa: E402
import prstate  # noqa: E402
import test_land  # noqa: E402
import verify  # noqa: E402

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


def derive(pr, last=None, now=T, wait=None):
    """pr's state at now, from its PR object's last and no-checks wait as stored."""
    return prstate.derive(prstate.github_facts(pr), prstate.prior(last, wait), now)


def wait(since, sha="s1"):
    """A PR object's no-checks wait: since when head sha has read with none."""
    return {"sha": sha, "no_checks_since": since}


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
        for ref in ("topic/sub.lockx", "a/b.c/d", "x/github.com/a/b/pull/3", "v1.2/rc_1-x", "feat/HEAD", "HEADx"):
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
                    # a ref git refuses: a part that is empty, starts with a dot or ends in .lock, and the branch HEAD.
                    COMPARE.replace("feat/direct-land", "topic/./sub"), COMPARE.replace("feat/direct-land", "topic/.draft/sub"),
                    COMPARE.replace("feat/direct-land", "topic/archive.lock"), COMPARE.replace("main...", "main.lock..."),
                    COMPARE.replace("feat/direct-land", "HEAD"), COMPARE.replace("main...", "HEAD..."),
                    # a part starting with -, which git refuses at the front and a command line reads as an option.
                    COMPARE.replace("feat/direct-land", "-topic"), COMPARE.replace("main...", "-main..."),
                    COMPARE.replace("feat/direct-land", "feat/-x"),
                    # a backslash, which a browser reads as /, so /pull/12\..\13 opens #13.
                    PR + "\\..\\13", PR + "/files\\..\\..\\13", "https://github.com/o/r.js\\../pull/12", PR + "?a=\\",
                    COMPARE.replace("feat/direct-land", "feat\\x")):
            with self.subTest(url):
                self.assertIsNone(keys.change_ref(url))
                self.assertIsNone(keys.change_ref(url, strict=True))
                self.assertIsNone(keys.change_key(url))


class Facts(unittest.TestCase):
    """prstate.github_facts, the GitHub source of a change's facts: exactly FACTS, which PR 2's land source reuses."""

    def test_github_facts_returns_exactly_the_facts_contract(self):
        bare = {"state": "OPEN", "headRefOid": "s1"}
        for pr in (node(), node(state="MERGED", **NO_CHECKS), bare):
            with self.subTest(pr):
                self.assertEqual(sorted(prstate.github_facts(pr)), sorted(prstate.FACTS))
        self.assertIsNone(prstate.github_facts(bare)["number"], "number may be None")
        facts = prstate.github_facts(node())
        self.assertEqual({k: derive(node())[k] for k in prstate.FACTS}, facts, "the state holds its facts by name")

    def test_facts_with_no_lifecycle_or_head_are_refused(self):
        # One check for every source of facts and PR.observe: derive trusts what it passes.
        good = prstate.github_facts(node())
        self.assertEqual(prstate.check_facts(good), good)
        for pr in ({"headRefOid": "s9"}, node(state=None), node(state="DRAFT"), node(headRefOid="")):
            with self.subTest(pr), self.assertRaises(ValueError):
                prstate.github_facts(pr)
        for facts in (dict(good, state=None), dict(good, state="DRAFT"), dict(good, sha=None), dict(good, sha=""),
                      {k: v for k, v in good.items() if k != "checks"}, None, [good]):
            with self.subTest(facts=facts), self.assertRaises(ValueError):
                prstate.check_facts(facts)

    def test_facts_pass_as_facts_alone_so_no_derived_field_seeds_derive(self):
        # An envelope's ready, wait or flag age is derive's to make: an old no_checks_since on a head with checks, or a
        # flags_since with no flags, is dropped with any other key, before derive.
        good = prstate.github_facts(node())
        old = {"ready": False, "next": "x", "flags": ["conflict"], "no_checks_since": at(0), "flags_since": at(0),
               "wake_key": "x/y/z", "read_at": at(0), "viewer": "me"}
        self.assertEqual(prstate.check_facts(dict(good, **old)), good)
        s = prstate.derive(prstate.check_facts(dict(good, **old)), {}, T)
        self.assertEqual((s["ready"], s["flags"]), (True, []))
        self.assertEqual([k for k in ("no_checks_since", "flags_since", "read_at", "viewer") if k in s], [])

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
        before = derive(node(**NO_CHECKS), first, T + prstate.NO_CHECKS_S - 1, wait(at(T)))
        self.assertEqual((before["no_checks_since"], before["ready"], before["next"]), (at(T), False, "no checks yet"))
        after = derive(node(**NO_CHECKS), before, T + prstate.NO_CHECKS_S, wait(at(T)))
        self.assertEqual((after["no_checks_since"], after["ready"], after["next"]), (at(T), True, "human merges"))
        pushed = derive(node(headRefOid="s2", **NO_CHECKS), after, T + 1000, wait(at(T)))
        self.assertEqual((pushed["no_checks_since"], pushed["ready"]), (at(T + 1000), False), "a new head waits again")
        self.assertNotIn("no_checks_since", derive(node(), after, T + 1000, wait(at(T))), "a head with checks waits not")

    def test_the_wait_is_the_objects_own_whatever_its_last_read(self):
        # Its last read may be a closed read of another head, or an earlier build's with no sha: the wait at the open
        # head resumes. A last read's no_checks_since is no wait.
        hour_ago = wait(at(T - 3600))
        for last in ({}, {"state": "OPEN", "read_at": at(T)}, derive(node(state="CLOSED", headRefOid="s2", **NO_CHECKS)),
                     derive(node(state="MERGED", **NO_CHECKS))):
            with self.subTest(last=last):
                s = derive(node(**NO_CHECKS), last, T, hour_ago)
                self.assertEqual((s["no_checks_since"], s["ready"]), (at(T - 3600), True))
        s = derive(node(**NO_CHECKS), dict(derive(node(**NO_CHECKS)), no_checks_since=at(T - 3600)), T)
        self.assertEqual((s["no_checks_since"], s["ready"]), (at(T), False))
        s = derive(node(**NO_CHECKS), {}, T, wait(at(T - 3600), sha="s0"))
        self.assertEqual((s["no_checks_since"], s["ready"]), (at(T), False), "a wait on another head")

    def test_a_lifecycle_only_prior_with_no_sha_carries_no_flags_since(self):
        prior = {"state": "OPEN", "read_at": at(T), "no_checks_since": at(T), "flags": ["conflict"],
                 "flags_since": at(T)}
        s = derive(node(mergeable="CONFLICTING", **NO_CHECKS), prior, T + 1000)
        self.assertEqual((s["no_checks_since"], s["flags_since"]), (at(T + 1000), at(T + 1000)))

    def test_only_checks_github_never_started_count_as_none(self):
        first = derive(node(**BILLING))
        self.assertEqual((first["checks"]["rollup"], first["flags"], first["next"]), ("BLOCKED", [], "CI blocked: billing"))
        self.assertTrue(derive(node(**BILLING), first, T + prstate.NO_CHECKS_S, wait(at(T)))["ready"])

    def test_the_grace_is_an_open_changes_alone(self):
        hour_ago = wait(at(T - 3600))
        graced = derive(node(**NO_CHECKS), None, T, hour_ago)
        self.assertTrue(graced["ready"])
        for state in ("MERGED", "CLOSED"):
            with self.subTest(state):
                s = derive(node(state=state, **NO_CHECKS), graced, T, hour_ago)
                self.assertEqual((s["next"], s["ready"]), ("close", False))
                self.assertNotIn("no_checks_since", s, "no wait read, none started")

    def test_the_grace_changes_no_wake_key(self):
        for more, ready in (({}, True), ({"mergeable": "CONFLICTING"}, False),
                            ({"reviewThreads": {"nodes": [{"id": "T1", "path": "a.py"}]}}, False)):
            with self.subTest(more):
                waiting = derive(node(**NO_CHECKS, **more))
                graced = derive(node(**NO_CHECKS, **more), waiting, T + prstate.NO_CHECKS_S, wait(at(T)))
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
    object's observe derives with; with a state root and home of its own, empty, and no LEDGER_DIR, whose parent cos
    land takes for the state root, so a compare key's read, which reaches cos land, reads no machine.json of the
    caller's."""

    def setUp(self):
        empty = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, empty, True)
        patch = mock.patch.dict(os.environ, COS_STATE=empty, HOME=empty)
        patch.start()
        self.addCleanup(patch.stop)
        os.environ.pop("LEDGER_DIR", None)

    def gh(self, nodes):
        def gh(url, *args, **kwargs):
            self.timeouts.append(kwargs.get("timeout"))
            return json.dumps({"data": {"v": {"login": "me"}, **{f"p{i}": {"pullRequest": n} for i, n in enumerate(nodes)}}})
        self.timeouts = []
        return mock.patch.object(prstate, "gh", gh)

    def test_a_live_read_derives_as_the_pr_object_does_from_the_same_facts_prior_and_clock(self):
        url = "https://github.com/o/r/pull/1"
        for pr in (node(), node(**NO_CHECKS), node(mergeable="CONFLICTING", **NO_CHECKS), node(state="MERGED")):
            prior = prstate.prior(derive(pr, None, T), wait(at(T)))
            with self.subTest(pr), self.gh([pr]):
                live = change.read([url], {url: prior}, T + prstate.NO_CHECKS_S, timeout=30)[url]
                facts = prstate.states([url])[url]
            # As PR.observe stores it, but for its read_at: the state from the facts alone, and who read it.
            durable = dict(prstate.derive(prstate.check_facts(facts), prior, T + prstate.NO_CHECKS_S),
                           viewer=facts["viewer"])
            self.assertEqual(live, durable)
            self.assertEqual(live["viewer"], "me")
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
        with self.gh([]), mock.patch("sys.stderr", new_callable=io.StringIO) as err:
            self.assertEqual(change.read([COMPARE, embedded]), {COMPARE: None, embedded: None})
        self.assertEqual(self.timeouts, [], "a compare key asks GitHub nothing, nor a PR URL inside its branch")
        self.assertEqual(err.getvalue(), "".join(f"cos land: {k}: machine.json enrolls no repo (land_repos)\n"
                                                 for k in (COMPARE, embedded)), "with no repo enrolled, none")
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

    def test_a_live_read_derives_from_its_facts_alone(self):
        # A source's facts with an old flag age on a clean head: change.read derives none, as PR.observe derives none.
        facts = dict(prstate.github_facts(node()), flags_since=at(0), no_checks_since=at(0), ready=False)
        with mock.patch.object(prstate, "states", lambda keys, timeout=60: {PR: facts}):
            s = change.read([PR], now=T)[PR]
        self.assertEqual((s["ready"], [k for k in ("flags_since", "no_checks_since") if k in s]), (True, []))

    def test_a_branch_read_takes_the_first_of_its_prs_read_open_at_a_head(self):
        # Its query asks for open PRs: one with no lifecycle, another state or no head answers nothing (find_pr would
        # promote the branch on it), and the next does.
        tree = "https://github.com/o/r/tree/feat"
        mine = {"headRepository": {"nameWithOwner": "o/r"}, "headRefName": "feat", "number": 1,
                "url": "https://github.com/o/r/pull/1"}
        good = dict(mine, state="OPEN", number=2, url="https://github.com/o/r/pull/2", headRefOid="s2")
        for bad in (dict(mine, headRefOid="s1"), dict(mine, state="CLOSED", headRefOid="s1"),
                    dict(mine, state="OPEN", headRefOid=""), dict(mine, state="OPEN", headRefOid=["s1"])):
            for nodes, want in (([bad, good], good["url"]), ([bad], None)):
                reply = json.dumps({"data": {"v": {"login": "me"}, "p0": {"pullRequests": {"nodes": nodes}}}})
                with self.subTest(bad=bad, nodes=len(nodes)), mock.patch.object(prstate, "gh", lambda *a, **k: reply):
                    self.assertEqual((prstate.states([tree])[tree] or {}).get("url"), want)

    def test_a_node_with_a_head_but_no_lifecycle_is_unread_and_the_others_kept(self):
        # Its facts are no change's: the poller counts it unread, so it neither passes as a read nor promotes a branch.
        urls = [f"https://github.com/o/r/pull/{n}" for n in (1, 2)]
        for read in (prstate.states, lambda keys: change.read(keys, now=T)):
            with self.subTest(read), self.gh([{"headRefOid": "s9", "headRefName": "feat"}, node()]), \
                    mock.patch("sys.stderr", new_callable=io.StringIO) as err:
                got = read(urls)
            self.assertEqual([s and s["sha"] for s in got.values()], [None, "s1"])
            self.assertIn(f"prstate: {urls[0]}: ValueError", err.getvalue())

    def test_cos_gh_reads_a_pr_in_any_spelling_with_its_owners_account(self):
        # cos-gh picks the account from the URL it is given, matching github.com in lowercase: a PR in capitals goes
        # as its key, and its state stays under the spelling asked.
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(subprocess.run, ["rm", "-rf", str(tmp)])
        (tmp / "reply.json").write_text(json.dumps({"data": {"v": {"login": "me"}, "p0": {"pullRequest": node()}}}))
        stub = tmp / "gh"
        stub.write_text(f'#!/bin/sh\necho "$*" >>{tmp}/log\ncase "$1 $2" in\n  "auth token") echo t ;;\n'
                        f'  "api graphql") cat {tmp}/reply.json ;;\nesac\n')
        stub.chmod(0o755)
        upper = "HTTPS://GITHUB.COM/O/R/PULL/1"
        with mock.patch.dict(os.environ, {"COS_GH_BIN": str(stub)}):
            got = prstate.states([upper])
        self.assertEqual((list(got), got[upper]["sha"]), ([upper], "s1"))
        self.assertEqual((tmp / "log").read_text().splitlines()[0], "auth token --user o")

    def test_the_package_reader_loads_its_own_keys_module(self):
        # As cos.bin.prstate (the durable endpoint's), its keys is its sibling, whatever top-level keys is loaded.
        code = ("import json, sys, types; sys.modules['keys'] = types.ModuleType('keys'); sys.path.insert(0, sys.argv[1]);"
                "from cos.bin import prstate; prstate.gh = lambda *a, **k: sys.argv[2];"
                "print(prstate.states(['https://github.com/o/r/pull/1'])['https://github.com/o/r/pull/1']['sha'])")
        reply = json.dumps({"data": {"v": {"login": "me"}, "p0": {"pullRequest": node()}}})
        got = subprocess.run([sys.executable, "-c", code, str(Path(__file__).resolve().parents[1]), reply],
                             capture_output=True, text=True, timeout=60)
        self.assertEqual((got.returncode, got.stdout, got.stderr), (0, "s1\n", ""))

    def test_a_land_read_that_fails_reads_its_compare_keys_none_and_the_prs_beside_them(self):
        import land
        for fails, why in ((mock.patch.dict(sys.modules, {"land": None}),
                            "ModuleNotFoundError('import of land halted; None in sys.modules')"),
                           (mock.patch.object(land, "facts", side_effect=RuntimeError("no git")), "RuntimeError('no git')")):
            with self.subTest(why):
                with self.gh([node()]), fails, mock.patch("sys.stderr", new_callable=io.StringIO) as err:
                    got = prstate.states([PR, COMPARE])
                self.assertEqual((got[PR] and got[PR]["sha"], got[COMPARE]), ("s1", None))
                self.assertEqual(err.getvalue(), f"prstate: {COMPARE}: {why}\n")

    def test_the_default_clock_is_read_once_the_facts_are(self):
        clock = [T]

        def gh(url, *args, **kwargs):
            clock[0] = T + prstate.NO_CHECKS_S  # the read took until the wait was over
            return json.dumps({"data": {"v": {"login": "me"}, "p0": {"pullRequest": node(**NO_CHECKS)}}})
        prior = prstate.prior(derive(node(**NO_CHECKS), None, T - 1), wait(at(T - 1)))
        with mock.patch.object(prstate, "gh", gh), mock.patch.object(change.time, "time", lambda: clock[0]):
            self.assertTrue(change.read([PR], {PR: prior})[PR]["ready"])
        with mock.patch.object(prstate, "gh", gh):
            self.assertFalse(change.read([PR], {PR: prior}, now=T)[PR]["ready"], "an explicit now is kept")

    def test_the_cli_fails_an_unread_key_with_one_stderr_line(self):
        # A read state prints as JSON: cos-evidence.sh runs it against a stub gh.
        for key, why in ((COMPARE, f"cos land: {COMPARE}: machine.json enrolls no repo (land_repos)\n"
                                   f"change: no read of {COMPARE}"),
                         ("7", "change: 7 is no change key")):
            got = subprocess.run(["python3", change.__file__, "read", key], capture_output=True, text=True, timeout=60)
            self.assertEqual((got.returncode, got.stdout, got.stderr), (1, "", why + "\n"))

    def test_the_cli_prints_a_urls_change_key(self):
        # A malformed poller setting is no key's concern: key never loads prstate, whose import reads it.
        bad = dict(os.environ, COS_NO_CHECKS_S="invalid", COS_POLL_S="x", COS_SETTLE_MAX_MIN="y")
        for url, out in (("https://github.com/O/R/pull/7/files", (0, "https://github.com/o/r/pull/7\n", "")),
                         (COMPARE, (0, COMPARE + "\n", "")), ("7", (1, "", "change: 7 is no change key\n"))):
            for env in (None, bad):
                got = subprocess.run(["python3", change.__file__, "key", url], capture_output=True, text=True,
                                     timeout=60, env=env)
                self.assertEqual((got.returncode, got.stdout, got.stderr), out, env and "bad settings")


class CallerState(unittest.TestCase):
    def test_reads_of_an_unenrolled_compare_key_touch_no_state_root_of_the_callers(self):
        # The caller's state root, named by COS_STATE or, as a lead's is, by LEDGER_DIR's parent, enrolls the cos repo,
        # its ledger the one COMPARE names, at a remote that does not exist.
        state = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, state, True)
        (state / "machine.json").write_text(json.dumps({"reason": "mini", "land_repos": {"0xjgv/cos": {
            "remote": f"file://{state}/remote.git", "default": "main", "check": "true", "ledger": str(state / "cos-cos")}}}))
        tests = [f"test_change.Read.{name}" for name in ("test_a_key_with_no_source_and_a_failed_read_are_none",
                                                         "test_the_cli_fails_an_unread_key_with_one_stderr_line")]
        caller = {k: v for k, v in os.environ.items() if k != "LEDGER_DIR"}
        for named in ({"COS_STATE": str(state)}, {"LEDGER_DIR": str(state / "cos-cos")}):
            with self.subTest(named=named):
                got = subprocess.run([sys.executable, "-m", "unittest", *tests], cwd=Path(__file__).parent,
                                     capture_output=True, text=True, timeout=120, env=dict(caller, **named))
                self.assertEqual(got.returncode, 0, got.stderr)
                self.assertFalse((state / "land").exists())


class LandRead(test_land.Land):
    """A compare key's read: land.facts through prstate.states, then derive, against test_land's bare remote enrolled
    in a temp machine.json, in this process with the fixture's environment; gh logs each call to gh.log, which no read
    may add to."""

    CHECK = "true"

    def setUp(self):
        super().setUp()
        self.real_git = shutil.which("git")
        patch = mock.patch.dict(os.environ, self.env, clear=True)
        patch.start()
        self.addCleanup(patch.stop)
        verify.env.cache_clear()  # its git environment, read from os.environ once
        self.addCleanup(verify.env.cache_clear)
        gh = mock.patch.object(prstate, "gh", lambda *a, **k: self.fail(f"gh ran: {a}"))
        gh.start()
        self.addCleanup(gh.stop)

    def gh_calls(self):
        log = self.tmp / "gh.log"
        return log.read_text() if log.exists() else ""

    def read(self, *keys_, **kwargs):
        """change.read of keys_, then what it printed on stderr; it runs no gh."""
        before = self.gh_calls()
        with mock.patch("sys.stderr", new_callable=io.StringIO) as err:
            got = change.read(list(keys_), **kwargs)
        self.assertEqual(self.gh_calls(), before, "gh ran")
        return got, err.getvalue()

    def state(self, key):
        got, err = self.read(key)
        self.assertIsNotNone(got[key], err)
        return got[key]

    def judged(self, sha, verdict):
        """The task's check's cos verify record at sha: verdict pass or fail, as cos verify writes it."""
        records = self.tmp / "state/verify"
        records.mkdir(parents=True, exist_ok=True)
        (records / f"{sha}.running").touch()  # the marker a run makes before its record
        passed = verdict == "pass"
        (records / f"{sha}.json").write_text(json.dumps({"sha": sha, "command": "make test", "exit": 0 if passed else 1,
                                                         "verdict": verdict, "why": [] if passed else ["exit 1"],
                                                         "units": None}))

    def test_a_compare_key_reads_merged_only_once_its_branchs_current_tip_is_in_main(self):
        approved, _ = self.change("feat")
        key, base = self.key("feat"), self.main()
        s = self.state(key)
        self.assertEqual({k: s[k] for k in ("state", "sha", "number", "url", "branch", "base", "base_sha", "base_oid",
                                            "head_repo", "title", "merged_at", "merged_by", "review", "ready")},
                         {"state": "OPEN", "sha": approved, "number": None, "url": key, "branch": "feat",
                          "base": "main", "base_sha": base, "base_oid": base, "head_repo": "0xjgv/cos",
                          "title": "Task feat", "merged_at": None, "merged_by": "", "review": "REVIEW_REQUIRED",
                          "ready": False})
        self.assertEqual(s["diff"], {"additions": 1, "deletions": 0, "files": 1,
                                     "top": [{"path": "feat.txt", "additions": 1, "deletions": 0}]})
        self.assertEqual(s["committed_at"], at(int(self.git(self.work, "log", "-1", "--format=%ct", approved))))
        newer = self.branch("feat", {"feat.txt": "newer\n"}, start="feat")
        self.git(self.work, "push", "-q", "origin", f"{approved}:refs/heads/main")
        s = self.state(key)
        self.assertEqual((s["state"], s["sha"], s["base_sha"]), ("OPEN", newer, approved),
                         "an approved head in main, its branch's newer tip not, reads open")
        self.git(self.work, "push", "-q", "origin", f"{newer}:refs/heads/main")
        s = self.state(key)
        self.assertEqual((s["state"], s["sha"], s["merged_at"], s["merged_by"], s["next"]),
                         ("MERGED", newer, "", "", "close"), "merged by another way than cos land")

    def test_a_tip_cos_land_pushed_reads_merged_by_it_and_a_dropped_tasks_tip_closed_until_it_is_in_main(self):
        head, q = self.change("ship")
        self.passed()
        written = next(ev["at"] for ev in json.loads(self.ledger("show", "ship", "--json").stdout)["history"]
                       if f"land_{q}" in (ev.get("fields") or {}))
        s = self.state(self.key("ship"))
        self.assertEqual((s["state"], s["sha"], s["merged_at"], s["merged_by"], s["updated_at"]),
                         ("MERGED", head, written, "cos land", written))
        # A head another session pushed to main: the pass records it landed, but cos land did not push it.
        other, q = self.change("other")
        self.git(self.work, "push", "-q", "origin", f"{other}:refs/heads/main")
        self.passed()
        self.assertEqual(self.fields("other")[f"land_{q}"], f"landed {other} #0")
        s = self.state(self.key("other"))
        self.assertEqual((s["state"], s["merged_at"], s["merged_by"]), ("MERGED", "", ""))
        gone, _ = self.change("gone")
        self.ledger("set", "gone", "state=dropped")
        self.assertEqual(self.state(self.key("gone"))["state"], "CLOSED")
        self.git(self.work, "push", "-q", "origin", f"{gone}:refs/heads/main", "--force")
        s = self.state(self.key("gone"))
        self.assertEqual((s["state"], s["merged_at"], s["merged_by"]), ("MERGED", "", ""), "a dropped task's tip in main")

    def test_conflict_and_ci_failed_are_the_only_flags_a_land_change_sets(self):
        clash, _ = self.change("clash", {"a.txt": "theirs\n"}, check="make test")
        calm, _ = self.change("calm", check="make test")
        self.branch("main", {"a.txt": "ours\n"})
        cases = []
        for verdict in (None, "fail", "pass"):
            if verdict:
                self.judged(clash, verdict)
                self.judged(calm, verdict)
            got, err = self.read(self.key("clash"), self.key("calm"), now=T)
            self.assertEqual(err, "")
            cases += [(verdict, "clash", got[self.key("clash")]), (verdict, "calm", got[self.key("calm")])]
        for verdict, task, s in cases:
            with self.subTest(verdict=verdict, task=task):
                want = (["conflict"] if task == "clash" else []) + (["ci-failed"] if verdict == "fail" else [])
                self.assertEqual(s["flags"], want)
                self.assertEqual(s["checks"]["rollup"], {None: "EXPECTED", "fail": "FAILURE", "pass": "SUCCESS"}[verdict])
                self.assertEqual((s["changes_on_head"], s["threads"], s["comments"], s["ready"]), (False, [], [], False))
                self.assertEqual(s["next"], "lead fixing" if want else "CI running" if verdict is None else
                                 "waiting on review")
        waiting = next(s for verdict, task, s in cases if verdict is None and task == "calm")
        self.assertEqual(waiting["checks"]["pending"], ["cos verify"])
        later = prstate.derive(prstate.check_facts(waiting), prstate.prior(waiting, wait(at(T))), T + prstate.NO_CHECKS_S)
        self.assertEqual((later["ready"], "no_checks_since" in later), (False, False), "no record gets no grace")

    def test_a_read_that_fails_is_none_named_on_stderr_and_spares_the_other_keys(self):
        self.change("feat")
        self.change("gone")
        feat, gone = self.key("feat"), self.key("gone")
        self.git(self.work, "push", "-q", "origin", ":refs/heads/gone")
        got, err = self.read(feat, gone)
        self.assertEqual((got[feat]["state"], got[gone]), ("OPEN", None))
        self.assertEqual(err, f"cos land: {gone}: no branch gone on the remote\n")
        for key, why in ((self.key("feat", base="dev"), "not a change of 0xjgv/cos onto main in cos-cos"),
                         (self.key("feat", ledger="cos-x"), "not a change of 0xjgv/cos onto main in cos-cos"),
                         (self.key("feat", repo="0xjgv/other"), "not a change of 0xjgv/cos onto main in cos-cos")):
            with self.subTest(key=key):
                self.assertEqual(self.read(key), ({key: None}, f"cos land: {key}: {why}\n"))
        self.branch("feat", {"feat.txt": "newer\n"}, start="feat")
        test_land.stub(self.tmp / "bin", "git", f'for a; do [ "$a" = fetch ] && {{ echo "fatal: offline" >&2; exit 128; }}; '
                                                f'done; exec {self.real_git} "$@"')
        self.assertEqual(self.read(feat), ({feat: None}, f"cos land: {feat}: feat cannot be fetched: fatal: offline\n"))
        test_land.stub(self.tmp / "bin", "git", f'for a; do [ "$a" = ls-remote ] && exec sleep 60; done; '
                                                f'exec {self.real_git} "$@"')
        started = time.monotonic()
        got, err = self.read(feat, timeout=1)
        self.assertLess(time.monotonic() - started, 30)
        self.assertEqual(got, {feat: None})
        self.assertRegex(err, rf"\Acos land: {re.escape(feat)}: the remote cannot be read: .*timed out after 1 seconds\n\Z")
        test_land.stub(self.tmp / "bin", "git", f'exec {self.real_git} "$@"')
        test_land.stub(self.tmp / "bin", "ledger", 'echo "ledger: down" >&2; exit 1')
        self.assertEqual(self.read(feat), ({feat: None}, f"cos land: feat: ledger show failed: ledger: down\n"
                                                         f"cos land: {feat}: its task cannot be read\n"))
        self.enroll()
        (self.tmp / "state/machine.json").write_text((self.tmp / "state/machine.json").read_text().replace(
            str(self.remote), str(self.tmp / "nowhere.git")))
        got, err = self.read(feat, gone)
        self.assertEqual(got, {feat: None, gone: None})
        self.assertRegex(err, rf"\Acos land: {re.escape(feat)}: the remote cannot be read: .+\n"
                              rf"cos land: {re.escape(gone)}: the remote cannot be read: .+\n\Z")
        self.enroll(land_repos=None)
        self.assertEqual(self.read(feat), ({feat: None}, f"cos land: {feat}: machine.json enrolls no repo (land_repos)\n"))

    def test_a_read_installs_the_clone_only_while_no_pass_holds_the_land_lock_and_leaves_no_ref_of_its_own(self):
        self.change("feat")
        key, home = self.key("feat"), self.home()
        home.mkdir(parents=True)
        with open(home / "land.lock", "a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self.assertEqual(self.read(key), ({key: None},
                                              f"cos land: {key}: no clone here yet, and a pass holds the land lock\n"))
            self.assertFalse((home / "repo.git").exists())
        self.assertEqual(self.state(key)["state"], "OPEN")
        self.assertEqual(self.git(home / "repo.git", "for-each-ref", "refs/land-read/"), "")

    def test_a_git_that_cannot_say_whether_the_tip_is_in_main_or_held_reads_none(self):
        head, _ = self.change("feat")
        key, base, clone = self.key("feat"), self.main(), self.home() / "repo.git"
        self.assertEqual(self.state(key)["state"], "OPEN")
        for failing, why in (("merge-base", f"git cannot say whether {head[:7]} is in {base[:7]}"),
                             ("cat-file", f"git cannot read {clone}")):
            with self.subTest(failing=failing):
                test_land.stub(self.tmp / "bin", "git", f'for a; do [ "$a" = {failing} ] && {{ echo "fatal: bad '
                                                        f'object" >&2; exit 128; }}; done; exec {self.real_git} "$@"')
                self.assertEqual(self.read(key), ({key: None}, f"cos land: {key}: {why}: fatal: bad object\n"))

    def test_the_package_reader_and_cos_pr_read_a_compare_key(self):
        # As cos pr loads it: cos.bin.prstate, with cos/bin on no path the caller set.
        head, _ = self.change("feat")
        key, root = self.key("feat"), str(test_land.ROOT)
        read = (f"import sys; sys.path.insert(0, {root!r}); from cos.bin import change; "
                f"print(change.read([{key!r}])[{key!r}]['state'])")
        pr = f"import sys; sys.path.insert(0, {root!r}); from cos import cli; sys.exit(cli.main(['pr', 'feat']))"
        env = dict(self.env, LEDGER_DIR=str(self.ledger_dir))
        got = subprocess.run([sys.executable, "-c", read], capture_output=True, text=True, timeout=120, env=env)
        self.assertEqual((got.returncode, got.stdout, got.stderr), (0, "OPEN\n", ""))
        got = subprocess.run([sys.executable, "-c", pr], capture_output=True, text=True, timeout=120, env=env)
        self.assertEqual((got.returncode, got.stderr), (0, ""))
        lines = got.stdout.splitlines()
        self.assertEqual((lines[0].split(f"({key}) ")[1], lines[-2], lines[-1]),
                         (f"feat @ {head[:7]} · open · mergeable: MERGEABLE", "ledger: feat state=review",
                          "state: CI running"))

    def test_the_live_and_the_durable_read_derive_one_state_from_the_same_facts_prior_and_clock(self):
        self.change("calm")
        self.change("clash", {"a.txt": "theirs\n"})
        merged, _ = self.change("merged")
        self.git(self.work, "push", "-q", "origin", f"{merged}:refs/heads/main", "--force")
        self.branch("main", {"a.txt": "ours\n"})
        for task in ("calm", "clash", "merged"):
            key = self.key(task)
            first = self.state(key)
            prior = prstate.prior(prstate.derive(prstate.check_facts(first), {}, T), None)
            with self.subTest(task):
                live, err = self.read(key, priors={key: prior}, now=T + 1000)
                facts = prstate.states([key])[key]
                # As the poller sends them to PR.observe, which derives with the object's prior at its clock.
                self.assertEqual(live[key], prstate.derive(prstate.check_facts(facts), prior, T + 1000))
                self.assertEqual((live[key]["flags"], err), (["conflict"] if task == "clash" else [], ""))
        # The command prints the same state for a clean head, whose state no clock changes.
        before = self.gh_calls()
        got = subprocess.run(["python3", change.__file__, "read", self.key("calm")], capture_output=True, text=True,
                             timeout=120, env=self.env)
        self.assertEqual((got.returncode, got.stderr, self.gh_calls()), (0, "", before))
        self.assertEqual(json.loads(got.stdout), self.state(self.key("calm")))


if __name__ == "__main__":
    unittest.main()
