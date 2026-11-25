import fcntl
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cos.bin import subs  # noqa: E402

URL = "https://github.com/o/r/pull/12"
A, B, C = "claude-code:aaaa", "claude-code:bbbb", "codex:cccc"
NOW = 1795607607

# Real claim files from ~/.local/state/cos/.sessions/claims, with the machine's paths and ids replaced.
CLAIMS = [
    {"v": 1, "repo": "acme/dotfiles", "branch": "main", "conv": "claude-code:08f5e37d-573c-4482-85bc-376220eeddca",
     "worktree": "/w/dotfiles", "sha": "9428d5504271ca9b562bc7c46cde74791d548a1c", "pushed": 1795607607,
     "at": "2026-11-25T11:53:32Z", "via": "push"},
    {"v": 1, "repo": "Acme/Service", "branch": "juan/cor-2570-scan-page-malware",
     "conv": "claude-code:0cb870c5-3e0d-45a3-b2a6-2411c4c99b3f", "worktree": "/w/service/.worktrees/scan",
     "sha": "4e94315e216c2b1014f50ac1c01074fd2ebfffb4", "pushed": 1795595844, "at": "2026-11-25T08:37:27Z",
     "via": "push", "declined": True},
    {"v": 1, "repo": "acme/service", "branch": "juan/cor-2570-pr-malware-default-block",
     "conv": "codex:0cb870c5", "worktree": "/w/service/.worktrees/block",
     "sha": "a0776af554252cd1417828564ea020fb6f191d55", "pushed": 1795607500, "at": "2026-11-25T11:51:41Z",
     "via": "push"},
]


def sub(conv, address=None, via="watch", push=None, worktree="/w"):
    return subs.subscriber(conv, address, worktree, via, push)


def pushed(sha, at=NOW):
    return {"sha": sha, "at": at}


def convs(entry):
    return [s["conv"] for s in entry["subscribers"]]


def claim_file(state, c):
    name = hashlib.sha256(f"{c['repo'].lower()}\n{c['branch']}".encode()).hexdigest()[:16]
    path = Path(state) / ".sessions/claims" / f"{name}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(c, indent=1))


WORKER = """
import sys, time
sys.path.insert(0, {root!r})
from cos.bin import subs
i = sys.argv[1]
def add(state):
    time.sleep(0.01)  # hold the lock long enough that, without it, writers overlap
    subs.add_pr(state, {url!r}, subs.subscriber("claude-code:p" + i, None, "/w", "watch"))
subs.update(add, {tmp!r}, wait=60)
"""


class Subs(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.file = subs.store(self.tmp)

    def up(self, fn):
        return subs.update(fn, self.tmp)

    def state(self):
        return subs.read(self.tmp)

    def test_missing_store_reads_empty_and_writes_nothing(self):
        self.assertEqual(subs.read(self.tmp), subs.empty())
        self.assertFalse(self.file.exists())
        self.assertFalse(self.file.with_suffix(".lock").exists())

    def test_default_root_is_the_state_root(self):
        env = {k: v for k, v in os.environ.items() if k != "LEDGER_DIR"}
        with mock.patch.dict(os.environ, {**env, "COS_STATE": self.tmp}, clear=True):
            self.assertEqual(subs.store(), Path(self.tmp) / ".sessions/subscriptions.json")

    def test_update_returns_the_value_and_saves(self):
        self.assertEqual(self.up(lambda s: (s["migrated"].update(x=1), "done")[1]), "done")
        self.assertEqual(self.state()["migrated"], {"x": 1})

    def test_twenty_processes_lose_no_entry(self):
        code = WORKER.format(root=str(ROOT), url=URL, tmp=self.tmp)
        procs = [subprocess.Popen([sys.executable, "-c", code, str(i)], stderr=subprocess.PIPE, text=True)
                 for i in range(20)]
        errors = [p.communicate()[1] for p in procs]
        self.assertEqual([p.returncode for p in procs], [0] * 20, errors)
        got = convs(self.state()["prs"][URL])
        self.assertEqual(sorted(got), sorted(f"claude-code:p{i}" for i in range(20)))
        events = [json.loads(line) for line in self.file.with_suffix(".jsonl").read_text().splitlines()]
        self.assertEqual([e["kind"] for e in events], ["subscribe"] * 20)

    def test_a_held_lock_is_busy_not_a_hang(self):
        self.up(lambda s: None)
        fd = os.open(self.file.with_suffix(".lock"), os.O_RDWR | os.O_CREAT)
        self.addCleanup(os.close, fd)
        self.up(lambda s: s["migrated"].update(x=1))
        fcntl.flock(fd, fcntl.LOCK_SH)
        self.assertEqual(self.state()["migrated"], {"x": 1})  # readers share
        called = []
        t = time.monotonic()
        with self.assertRaises(subs.Busy):
            subs.update(lambda s: called.append(1), self.tmp, wait=0.2)
        self.assertGreaterEqual(time.monotonic() - t, 0.2)
        fcntl.flock(fd, fcntl.LOCK_EX)
        with self.assertRaises(subs.Busy):
            subs.read(self.tmp, wait=0)
        self.assertEqual(called, [])

    def test_corrupt_store_raises_and_stays_unchanged(self):
        good = json.dumps(subs.empty())
        bad = ["not json", "", "[]", "null", '{"v": 2, "prs": {}, "branches": {}, "migrated": {}}',
               '{"v": 1, "prs": {}}', '{"v": 1, "prs": {"u": 1}, "branches": {}, "migrated": {}}',
               json.dumps({**subs.empty(), "branches": {"o/r b": {"subscribers": [{"conv": "no id", "status": "active"}]}}}),
               json.dumps({**subs.empty(), "prs": {URL: {"subscribers": [], "decisions": {}}}}),
               json.dumps({**subs.empty(), "branches": {"o/r b": {"subscribers": []}}}),
               json.dumps({**subs.empty(), "prs": {URL: {"subscribers": [], "decisions": [], "owner": 3}}}),
               json.dumps({**subs.empty(), "prs": {URL: {"subscribers": [], "decisions": [], "missed": "x"}}}), good[:-3]]
        self.file.parent.mkdir(parents=True)
        for text in bad:
            self.file.write_text(text)
            called = []
            for call in (lambda: subs.read(self.tmp), lambda: subs.update(lambda s: called.append(1), self.tmp)):
                with self.assertRaises(subs.Corrupt, msg=text):
                    call()
            self.assertEqual(self.file.read_text(), text)
            self.assertEqual(called, [])
        self.file.write_bytes(b"\xff\xfe")
        with self.assertRaises(subs.Corrupt):
            subs.read(self.tmp)

    def test_an_update_that_breaks_the_store_saves_nothing(self):
        self.up(lambda s: subs.add_pr(s, URL, sub(A)))
        before = self.file.read_text()
        with self.assertRaises(ValueError):
            self.up(lambda s: s["prs"][URL]["subscribers"].append({"conv": "junk"}))
        self.assertEqual(self.file.read_text(), before)

    def test_a_failing_function_saves_and_logs_nothing(self):
        def boom(s):
            subs.add_pr(s, URL, sub(A))
            raise RuntimeError("x")
        with self.assertRaises(RuntimeError):
            self.up(boom)
        self.assertFalse(self.file.exists())
        self.assertFalse(self.file.with_suffix(".jsonl").exists())

    def test_a_no_op_update_leaves_the_file_alone(self):
        self.up(lambda s: subs.add_pr(s, URL, sub(A)))
        before, inode = self.file.read_bytes(), self.file.stat().st_ino
        self.up(lambda s: subs.set_status(s, B, "offline"))
        self.assertEqual((self.file.read_bytes(), self.file.stat().st_ino), (before, inode))

    def test_log_queues_events_for_update_to_append(self):
        self.up(lambda s: subs.log(s, {"kind": "note", "text": "hi"}))
        self.up(lambda s: subs.log(s, {"kind": "note", "at": "2026-01-01T00:00:00Z"}))
        lines = [json.loads(line) for line in self.file.with_suffix(".jsonl").read_text().splitlines()]
        self.assertEqual([(e["v"], e["kind"]) for e in lines], [(1, "note")] * 2)
        self.assertEqual(lines[1]["at"], "2026-01-01T00:00:00Z")
        self.assertNotIn("_events", self.state())

    def test_subscriber_checks_its_arguments(self):
        s = sub(A, "me/a", via="push", push=pushed("x"))
        self.assertEqual((s["conv"], s["address"], s["status"], s["push"]), (A, "me/a", "active", pushed("x")))
        self.assertNotIn("offline", s)
        self.assertNotIn("push", sub(A))
        for args in (("not a conv", None, "/w", "push"), (A, None, "/w", "nope"), (A, None, "/w", "push", {"sha": 1})):
            with self.assertRaises(ValueError):
                subs.subscriber(*args)

    def test_add_branch_counts_each_push_once(self):
        def go(s, who, sha, at=NOW):
            return subs.add_branch(s, "O/R", "feat", sub(who, via="push", push=pushed(sha, at)))
        s = subs.empty()
        self.assertTrue(go(s, A, "s1"))
        self.assertFalse(go(s, A, "s1"))  # the same hook run twice
        self.assertFalse(go(s, B, "s1"))  # another session's no-op push sees the same reflog line
        self.assertEqual(convs(s["branches"]["o/r feat"]), [A])
        self.assertTrue(go(s, B, "s2", NOW + 5))  # B's own push adds B and replaces nobody
        entry = s["branches"]["o/r feat"]
        self.assertEqual(convs(entry), [A, B])
        self.assertEqual([x["push"]["sha"] for x in entry["subscribers"]], ["s1", "s2"])
        self.assertTrue(go(s, A, "s3", NOW + 9))  # A pushes again: updated in place
        self.assertEqual([(x["conv"], x["push"]["sha"]) for x in entry["subscribers"]], [(A, "s3"), (B, "s2")])
        self.assertEqual(entry["expires"], time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW + 9 + 7 * 86400)))
        self.assertEqual(entry["repo"], "o/r")

    def test_add_branch_keeps_a_decline_and_logs_once_per_subscriber(self):
        s = subs.empty()
        subs.add_branch(s, "o/r", "feat", sub(A, via="push", push=pushed("s1")))
        s["branches"]["o/r feat"]["subscribers"][0]["status"] = "declined"
        self.assertTrue(subs.add_branch(s, "o/r", "feat", sub(A, via="push", push=pushed("s2", NOW + 1))))
        held = s["branches"]["o/r feat"]["subscribers"]
        self.assertEqual([(x["status"], x["push"]["sha"]) for x in held], [("declined", "s2")])
        self.assertEqual([e["kind"] for e in s["_events"]], ["subscribe"])

    def test_add_branch_skips_a_push_already_promoted(self):
        s = subs.empty()
        subs.add_branch(s, "o/r", "feat", sub(A, via="push", push=pushed("s1")))
        subs.promote(s, "o/r", "feat", URL, {"number": 12})
        self.assertFalse(subs.add_branch(s, "o/r", "feat", sub(B, via="push", push=pushed("s1"))))
        self.assertEqual(s["branches"], {})
        self.assertEqual(convs(s["prs"][URL]), [A])

    def test_add_branch_needs_a_push(self):
        with self.assertRaises(ValueError):
            subs.add_branch(subs.empty(), "o/r", "feat", sub(A))

    def test_add_pr_appends_and_take_reorders_and_owns(self):
        s = subs.empty()
        self.assertTrue(subs.add_pr(s, URL.upper().replace("HTTPS", "https"), sub(A)))
        self.assertTrue(subs.add_pr(s, URL, sub(B)))
        self.assertFalse(subs.add_pr(s, URL, sub(A)))  # already there: no second entry
        self.assertEqual(convs(s["prs"][URL]), [A, B])
        self.assertIsNone(subs.owner(s, URL))
        self.assertTrue(subs.add_pr(s, URL, sub(C), take=True))
        self.assertEqual((convs(s["prs"][URL]), subs.owner(s, URL)), ([C, A, B], C))
        self.assertFalse(subs.add_pr(s, URL, sub(B), take=True))
        self.assertEqual((convs(s["prs"][URL]), subs.owner(s, URL)), ([B, C, A], B))
        kinds = [(e["kind"], e.get("from")) for e in s["_events"] if e["kind"] != "subscribe"]
        self.assertEqual(kinds, [("owner", None), ("owner", C)])  # a take is not a failover
        with self.assertRaises(ValueError):
            subs.add_pr(s, "https://example.com/x", sub(A))

    def test_add_pr_makes_a_declined_or_offline_watcher_active_and_refreshes_it(self):
        s = subs.empty()
        subs.add_pr(s, URL, sub(A, "me/old"))
        subs.decline(s, URL, A)
        self.assertFalse(subs.add_pr(s, URL, sub(A, "me/new", worktree="/w2")))
        held = s["prs"][URL]["subscribers"][0]
        self.assertEqual((held["status"], held["address"], held["worktree"]), ("active", "me/new", "/w2"))
        subs.set_status(s, A, "offline", "gone")
        subs.add_pr(s, URL, sub(A))
        self.assertEqual((held["status"], held["address"]), ("active", "me/new"))  # no address: the old one stays
        self.assertNotIn("offline", held)

    def test_set_owner_needs_a_subscriber(self):
        s = subs.empty()
        subs.add_pr(s, URL, sub(A))
        subs.add_pr(s, URL, sub(B))
        subs.set_owner(s, URL, A)
        subs.set_owner(s, URL, B)
        self.assertEqual(s["_events"][-1]["kind"], "failover")
        subs.set_owner(s, URL, None)
        self.assertIsNone(subs.owner(s, URL))
        with self.assertRaises(ValueError):
            subs.set_owner(s, URL, C)
        subs.decline(s, URL, A)
        with self.assertRaises(ValueError):
            subs.set_owner(s, URL, A)
        with self.assertRaises(KeyError):
            subs.set_owner(s, "https://github.com/o/r/pull/99", A)

    def test_set_status_records_offline_and_declined_is_sticky(self):
        s = subs.empty()
        subs.add_pr(s, URL, sub(A))
        subs.add_pr(s, URL, sub(B), take=True)
        subs.add_branch(s, "o/r", "feat", sub(A, via="push", push=pushed("s1")))
        subs.set_status(s, A, "offline", "session ended")
        held = {c: x for c, x in ((x["conv"], x) for x in s["prs"][URL]["subscribers"])}
        self.assertEqual(held[A]["status"], "offline")
        self.assertEqual(held[A]["offline"]["why"], "session ended")
        self.assertRegex(held[A]["offline"]["at"], r"^\d{4}-\d\d-\d\dT[\d:]{8}Z$")
        self.assertEqual(s["branches"]["o/r feat"]["subscribers"][0]["status"], "offline")  # url=None reaches branches
        self.assertEqual(held[B]["status"], "active")
        subs.set_status(s, A, "active", url=URL)
        self.assertEqual((held[A]["status"], "offline" in held[A]), ("active", False))
        self.assertEqual(s["branches"]["o/r feat"]["subscribers"][0]["status"], "offline")  # url scoped it
        subs.decline(s, URL, A)
        for status in ("active", "offline"):
            subs.set_status(s, A, status, "x", url=URL)
            self.assertEqual(held[A]["status"], "declined")
        self.assertEqual([e["kind"] for e in s["_events"] if e["kind"] != "subscribe"],
                         ["owner", "offline", "offline", "online", "decline"])
        with self.assertRaises(ValueError):
            subs.set_status(s, A, "gone")

    def test_decline_one_leaves_the_rest_and_clears_the_owner(self):
        s = subs.empty()
        subs.add_pr(s, URL, sub(A), take=True)
        subs.add_pr(s, URL, sub(B))
        subs.decline(s, URL, A)
        self.assertEqual([x["status"] for x in s["prs"][URL]["subscribers"]], ["declined", "active"])
        self.assertIsNone(subs.owner(s, URL))
        subs.add_pr(s, URL, sub(C))
        subs.decline(s, URL)
        self.assertEqual({x["status"] for x in s["prs"][URL]["subscribers"]}, {"declined"})
        subs.decline(s, "https://github.com/o/r/pull/99", A)  # unknown PR: nothing

    def test_decide_refuses_a_second_approve_or_reject_at_one_head(self):
        s = subs.empty()
        subs.add_pr(s, URL, sub(A))
        rec = lambda verdict, sha: {"id": "i", "verdict": verdict, "reason": "r", "sha": sha, "kind": "ready",
                                    "at": "2026-11-25T10:00:00Z", "by": "human"}
        self.assertTrue(subs.decide(s, URL, rec("approve", "h1")))
        self.assertFalse(subs.decide(s, URL, rec("approve", "h1")))
        self.assertFalse(subs.decide(s, URL, rec("reject", "h1")))
        self.assertTrue(subs.decide(s, URL, rec("note", "h1")))
        self.assertTrue(subs.decide(s, URL, rec("note", "h1")))
        self.assertTrue(subs.decide(s, URL, rec("reject", "h2")))
        self.assertEqual([(d["verdict"], d["sha"]) for d in subs.decisions(s, URL)],
                         [("approve", "h1"), ("note", "h1"), ("note", "h1"), ("reject", "h2")])
        self.assertEqual([e["kind"] for e in s["_events"]].count("decision"), 4)
        self.assertEqual(subs.decisions(s, "https://github.com/o/r/pull/99"), [])
        with self.assertRaises(KeyError):
            subs.decide(s, "https://github.com/o/r/pull/99", rec("approve", "h1"))

    def test_promote_merges_branch_subscribers_into_the_pr(self):
        s = subs.empty()
        subs.add_pr(s, URL, sub(A, "me/a", via="watch"))
        subs.add_pr(s, URL, sub(B))
        subs.decline(s, URL, B)
        subs.add_branch(s, "o/r", "feat", sub(C, via="push", push=pushed("s1")))
        subs.add_branch(s, "o/r", "feat", sub(A, "me/a2", via="push", push=pushed("s2", NOW + 1)))
        subs.add_branch(s, "o/r", "feat", sub(B, via="push", push=pushed("s3", NOW + 2)))
        subs.promote(s, "O/r", "feat", URL, {"number": 12, "state": "OPEN", "owner": "claude-code:evil", "ended_at": "x"})
        pr = s["prs"][URL]
        self.assertEqual(s["branches"], {})
        self.assertEqual(convs(pr), [A, B, C])  # A keeps its place, C is appended
        self.assertEqual([x["status"] for x in pr["subscribers"]], ["active", "declined", "active"])
        self.assertEqual((pr["subscribers"][0]["via"], pr["subscribers"][0]["address"]), ("watch", "me/a2"))
        self.assertEqual(pr["subscribers"][0]["push"]["sha"], "s2")
        self.assertEqual((pr["branch"], pr["head_repo"], pr["number"], pr["owner"], pr["ended_at"]),
                         ("feat", "o/r", 12, None, None))
        self.assertEqual(s["_events"][-1]["from"], "https://github.com/o/r/tree/feat")
        subs.promote(s, "o/r", "gone", URL, {})  # no branch entry: fields only, no event
        self.assertEqual(s["_events"][-1]["kind"], "promote")

    def test_promote_clears_an_owner_it_declines(self):
        s = subs.empty()
        subs.add_pr(s, URL, sub(A), take=True)
        declined = sub(A, via="push", push=pushed("s1"))
        declined["status"] = "declined"
        subs.add_branch(s, "o/r", "feat", declined)
        subs.promote(s, "o/r", "feat", URL, {})
        self.assertEqual((s["prs"][URL]["subscribers"][0]["status"], subs.owner(s, URL)), ("declined", None))

    def test_watching_an_ended_pr_opens_it_again(self):
        s = subs.empty()
        subs.add_pr(s, URL, sub(A))
        subs.end(s, URL, "CLOSED")
        self.assertEqual(subs.keys(s), [])
        subs.add_pr(s, URL, sub(B))
        self.assertEqual((subs.keys(s), s["prs"][URL]["state"], s["prs"][URL]["ended_at"]), ([URL], "OPEN", None))
        subs.end(s, URL, "MERGED")
        self.assertEqual(s["prs"][URL]["state"], "MERGED")

    def test_keys_are_open_prs_then_branches(self):
        s = subs.empty()
        subs.add_pr(s, URL, sub(A))
        subs.add_pr(s, "https://github.com/o/r/pull/13", sub(A))
        subs.add_branch(s, "o/R", "feat/x", sub(A, via="push", push=pushed("s1")))
        subs.end(s, "https://github.com/o/r/pull/13", "MERGED")
        self.assertEqual(subs.keys(s), [URL, "https://github.com/o/r/tree/feat/x"])

    def test_end_marks_once_and_drops_owner_and_missed(self):
        s = subs.empty()
        subs.add_pr(s, URL, sub(A), take=True)
        s["prs"][URL]["missed"] = {"key": "k", "packet": "p"}
        subs.end(s, URL, "MERGED")
        pr = s["prs"][URL]
        self.assertEqual((pr["state"], pr["owner"], pr["missed"]), ("MERGED", None, None))
        first = pr["ended_at"]
        pr["ended_at"] = "2026-11-01T00:00:00Z"
        subs.end(s, URL, "CLOSED")
        self.assertEqual((pr["state"], pr["ended_at"]), ("MERGED", "2026-11-01T00:00:00Z"))
        self.assertRegex(first, r"^\d{4}-\d\d-\d\dT[\d:]{8}Z$")
        subs.end(s, "https://github.com/o/r/pull/99", "MERGED")  # unknown PR: nothing
        self.assertEqual([e["kind"] for e in s["_events"]].count("end"), 1)

    def test_prune_drops_week_old_ended_prs_and_expired_branches(self):
        s = subs.empty()
        urls = [f"https://github.com/o/r/pull/{n}" for n in (1, 2, 3)]
        for u in urls:
            subs.add_pr(s, u, sub(A))
        subs.end(s, urls[0], "MERGED")
        subs.end(s, urls[1], "CLOSED")
        s["prs"][urls[0]]["ended_at"] = "2026-11-01T00:00:00Z"
        s["prs"][urls[1]]["ended_at"] = "2026-11-20T00:00:00Z"
        subs.add_branch(s, "o/r", "old", sub(A, via="push", push=pushed("s1", 1795000000)))
        subs.add_branch(s, "o/r", "new", sub(A, via="push", push=pushed("s2", 1795600000)))
        subs.prune(s, "2026-11-26T23:59:59Z")  # "old" expired on 2026-11-25
        self.assertEqual((sorted(s["prs"]), sorted(s["branches"])), (urls[1:], ["o/r new"]))
        subs.prune(s, "2026-11-27T00:00:00Z")  # pr 2 ended 2026-11-20T00:00:00Z: a week
        self.assertEqual(sorted(s["prs"]), [urls[2]])
        now = 1795600000 + 7 * 86400
        subs.prune(s, now - 1)
        self.assertEqual(sorted(s["branches"]), ["o/r new"])
        subs.prune(s, now)
        self.assertEqual(s["branches"], {})
        self.assertEqual([e["kind"] for e in s["_events"]].count("prune"), 4)

    def test_migrate_claims_imports_real_claim_files_once(self):
        for c in CLAIMS:
            claim_file(self.tmp, c)
        (Path(self.tmp) / ".sessions/claims/junk.json").write_text("{not json")
        self.up(lambda s: subs.migrate_claims(s, self.tmp))
        first = self.file.read_bytes()
        s = self.state()
        self.assertEqual(sorted(s["branches"]), ["acme/dotfiles main", "acme/service juan/cor-2570-pr-malware-default-block",
                                                 "acme/service juan/cor-2570-scan-page-malware"])
        e = s["branches"]["acme/service juan/cor-2570-scan-page-malware"]
        self.assertEqual((e["repo"], e["branch"], e["expires"]), ("acme/service", "juan/cor-2570-scan-page-malware",
                                                                  "2026-12-02T08:37:24Z"))
        x = e["subscribers"][0]
        self.assertEqual((x["conv"], x["status"], x["via"], x["worktree"], x["since"], x["push"]), (
            "claude-code:0cb870c5-3e0d-45a3-b2a6-2411c4c99b3f", "declined", "push", "/w/service/.worktrees/scan",
            "2026-11-25T08:37:27Z", pushed("4e94315e216c2b1014f50ac1c01074fd2ebfffb4", 1795595844)))
        self.assertEqual(s["branches"]["acme/dotfiles main"]["subscribers"][0]["status"], "active")
        self.assertEqual(sorted(s["migrated"]), ["claims"])
        self.assertEqual(len(CLAIMS), len(list((Path(self.tmp) / ".sessions/claims").glob("[0-9a-f]*.json"))))  # kept
        self.up(lambda s: subs.migrate_claims(s, self.tmp))
        self.assertEqual(self.file.read_bytes(), first)
        migrations = [json.loads(line) for line in self.file.with_suffix(".jsonl").read_text().splitlines()]
        self.assertEqual([(m["kind"], m["count"]) for m in migrations if m["kind"] == "migrate"], [("migrate", 3)])

    def test_migrate_claims_counts_only_appended_subscribers(self):
        claim_file(self.tmp, CLAIMS[0])
        self.up(lambda s: subs.add_branch(s, "acme/dotfiles", "main", sub(CLAIMS[0]["conv"], via="push", push=pushed("x"))))
        self.up(lambda s: subs.migrate_claims(s, self.tmp))
        self.assertEqual(len(self.state()["branches"]["acme/dotfiles main"]["subscribers"]), 1)
        migrate = [json.loads(line) for line in self.file.with_suffix(".jsonl").read_text().splitlines()][-1]
        self.assertEqual((migrate["kind"], migrate["count"]), ("migrate", 0))

    def test_migrate_claims_with_no_claims_still_records_itself(self):
        self.up(lambda s: subs.migrate_claims(s, self.tmp))
        self.assertEqual(list(self.state()["migrated"]), ["claims"])
        self.assertEqual(self.state()["branches"], {})

    def test_migrate_solo_imports_open_watch_tasks_once(self):
        task = lambda state, **fields: {"id": "t", "state": state, "fields": fields}
        tasks = [task("review", pr="https://github.com/O/R/pull/12", owner=A, cwd="/w/a", kind="solo"),
                 task("blocked", pr="https://github.com/o/r/pull/13", owner=B, cwd="/w/b"),
                 task("active", pr=URL, owner=C, cwd="/w/c"),
                 task("done", pr="https://github.com/o/r/pull/14", owner=A),
                 task("dropped", pr="https://github.com/o/r/pull/15", owner=A),
                 task("review", pr="https://github.com/o/r/pull/16", owner="no owner"),
                 task("review", owner=A),
                 task("review", pr="not a pr", owner=A),
                 {"id": "bare", "state": "review"}]
        self.up(lambda s: subs.migrate_solo(s, tasks))
        first = self.file.read_bytes()
        s = self.state()
        self.assertEqual(sorted(s["prs"]), [URL, "https://github.com/o/r/pull/13"])
        self.assertEqual(convs(s["prs"][URL]), [A, C])
        x = s["prs"][URL]["subscribers"][0]
        self.assertEqual((x["via"], x["status"], x["worktree"], x["address"]), ("watch", "active", "/w/a", None))
        self.assertEqual((s["prs"][URL]["state"], s["prs"][URL]["number"]), ("OPEN", 12))
        self.assertEqual(list(s["migrated"]), ["solo"])
        self.up(lambda s: subs.migrate_solo(s, tasks + [task("review", pr="https://github.com/o/r/pull/20", owner=A)]))
        self.assertEqual(self.file.read_bytes(), first)

    def test_both_migrations_in_one_update(self):
        claim_file(self.tmp, CLAIMS[0])
        self.up(lambda s: (subs.migrate_claims(s, self.tmp), subs.migrate_solo(s, [])))
        self.assertEqual(sorted(self.state()["migrated"]), ["claims", "solo"])


if __name__ == "__main__":
    unittest.main()
