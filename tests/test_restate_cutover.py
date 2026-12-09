"""Covers scripts/restate_cutover.py against a fake admin SQL API and a stub launchctl: see test_restate_cutover.md."""
import json
import os
import plistlib
import re
import subprocess
import sys
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wake_harness import ROOT, URL, Wakes, conv, pr_facts, pr_state  # noqa: E402

import prstate  # noqa: E402
import wakes  # noqa: E402

SCRIPT = ROOT / "scripts" / "restate_cutover.py"
LABEL = "com.0xjgv.restate-server"
CLOSED = "http://127.0.0.1:9"
ME, OTHER = "mini-person", "other-person"
SINCE = "2026-12-01T00:00:00Z"
NEWER = "2026-12-02T00:00:00Z"
HEAD = "aaaaaaa1"


def entry(n, k, person=ME, **more):
    """Session k's entry on PR n as the last Restate build stored it."""
    return {"owner": conv(n, k), "conv": conv(n, k), "address": f"{person}/s{k}", "worktree": f"/w/{n}/{k}",
            "via": "push", "person": person, "pane": f"block:{n}-{k}", "cwd": f"/c/{n}/{k}", "status": "active",
            "since": SINCE, "push": None, "offline": None, **more}


def stored(n, k, **more):
    """What wakes.db holds for entry(n, k)."""
    return {"conv": conv(n, k), "address": f"{ME}/s{k}", "worktree": f"/w/{n}/{k}", "via": "push",
            "pane": f"block:{n}-{k}", "cwd": f"/c/{n}/{k}", "status": "active", "since": SINCE, "push": None,
            "offline": None, **more}


def without(d, *names):
    return {k: v for k, v in d.items() if k not in names}


def last(n):
    return dict(pr_state(n), read_at=SINCE)


def ci(n, k):
    return {"pr": URL.format(n), "owner": conv(n, k), "sha": HEAD, "failed": ["unit"], "round": 2}


def pending(n, k, phase="delivered"):
    return {"key": last(n)["wake_key"], "to": conv(n, k), "at": SINCE, "gen": f"g{n}", "phase": phase, "tried": []}


def fixture(now):
    """{(service, key): state}, the old shapes, one PR or branch per rule."""
    u = URL.format
    old = {
        # Awaiting its ack: X (1) holds it, Y (2) is next. Its entries need each old rule: no cwd (1), no person (2),
        # an earlier build's owner (3), another machine's (4), no conversation (5), a repeat (1 again).
        ("PR", u(1)): {"subscribers": [without(entry(1, 1), "cwd"), without(entry(1, 2), "person"),
                                       entry(1, 3, owner="cos-cos/task-3", status="offline",
                                             offline={"why": "no ack", "at": SINCE}),
                                       entry(1, 4, person=OTHER), without(entry(1, 5), "conv"),
                                       entry(1, 1, worktree="/dup")],
                       "owner": conv(1, 1), "pending": pending(1, 1), "wake": {"key": last(1)["wake_key"], "packet": "WAKE 1"},
                       "delivered": {last(1)["wake_key"]: conv(1, 1)}, "last": last(1),
                       "no_checks": {"sha": HEAD, "no_checks_since": SINCE},
                       "acks": [{"key": "k0", "conv": conv(1, 1), "reason": "r", "ask": False, "popped": None, "at": SINCE}],
                       "decisions": [{"sha": "0000000", "verdict": "note", "reason": "n", "at": SINCE, "told": None}],
                       "ready": {"sha": "0000000", "number": 1}, "notified": {"0000000": True},
                       "settle": {"key": "k0", "first_seen": 1}, "backoff": {"key": "k0", "to": {}},
                       "popped": {"0000000": "2026-11-30T00:00:00Z"}},
        # An offer in flight to session 1, whose Owner counted CI round 2 at this head.
        ("PR", u(2)): {"subscribers": [entry(2, 1), entry(2, 2)], "pending": pending(2, 1, "offered"),
                       "wake": {"key": last(2)["wake_key"], "packet": "WAKE 2\nbody"}, "last": last(2)},
        ("PR", u(3)): {"subscribers": [entry(3, 1)], "ended": {"at": SINCE}, "told": {conv(3, 1): SINCE},
                       "last": dict(pr_state(3, state="MERGED", flags=()), read_at=SINCE)},
        ("PR", u(4)): {"subscribers": [entry(4, 1, person=OTHER), dict(entry(4, 2), person="", address="")],
                       "last": last(4)},
        # Another machine's session holds the wake.
        ("PR", u(5)): {"subscribers": [entry(5, 1, person=OTHER), entry(5, 2)], "owner": conv(5, 1),
                       "pending": pending(5, 1), "wake": {"key": last(5)["wake_key"], "packet": "WAKE 5"},
                       "delivered": {last(5)["wake_key"]: conv(5, 1)}, "last": last(5)},
        # An earlier build's pending: no phase, no tried.
        ("PR", u(6)): {"subscribers": [entry(6, 1)], "pending": without(pending(6, 1), "phase", "tried"),
                       "wake": {"key": last(6)["wake_key"], "packet": "WAKE 6"}, "last": last(6)},
        # A stale pending: its key goes from delivered.
        ("PR", u(7)): {"subscribers": [entry(7, 1)], "pending": pending(7, 1), "last": last(7),
                       "delivered": {last(7)["wake_key"]: conv(7, 1), "k7": conv(7, 1)}},
        # wakes.db holds 8 and 10 (ImportTests), 10 with a read of its own.
        ("PR", u(8)): {"subscribers": [entry(8, 1), entry(8, 3)], "last": last(8)},
        ("PR", u(10)): {"subscribers": [entry(10, 1)], "pending": pending(10, 1), "last": last(10),
                        "wake": {"key": last(10)["wake_key"], "packet": "WAKE 10"}, "acks": [{"key": "k10"}],
                        "delivered": {last(10)["wake_key"]: conv(10, 1), "k10": conv(10, 1)}},
        # Ended an hour ago: 1's close went unknown once, 2's delivered, 3 is still being told, 4 is another
        # machine's, 5's close went unknown REAPS times.
        ("PR", u(11)): {"subscribers": [entry(11, k, person=OTHER if k == 4 else ME) for k in range(1, 6)],
                        "ended": {"at": wakes.iso(now - 3600)}, "telling": {conv(11, 3): wakes.iso(now - 3600)},
                        "told": {conv(11, k): wakes.iso(now - 3000) for k in (1, 2, 4, 5)},
                        "last": dict(pr_state(11, state="MERGED", flags=()), read_at=SINCE), "acks": [{"key": "k11"}]},
        ("Branch", "o/r feat-a"): {"subscribers": [entry(9, 1, push={"sha": "c" * 7, "at": int(now) - 60}),
                                                   entry(9, 2, person=OTHER, push={"sha": "d" * 7, "at": int(now)})]},
        ("Branch", "o/r feat-b"): {"pr": {"url": u(1), "at": int(now) - 60}},
        ("Branch", "o/r feat-c"): {"pr": {"url": u(3), "at": int(now) - 60}},
        ("Branch", "o/r feat-d"): {"pr": {"url": u(8), "at": int(now) - 60}},
        ("Owner", conv(1, 1)): {"prs": {u(1): {"wake": {"key": last(1)["wake_key"], "at": 1764547200}, "ci": ci(1, 1),
                                               "rerequested": {"rev1": HEAD}, "ready": {HEAD: "2026-12-02T00:00:00Z"},
                                               "close": {"result": "unknown", "why": "w", "told": SINCE, "try": 3},
                                               "delivery": {"result": "delivered"}, "nudged": "k0"},
                                        u(3): {"close": {"result": "delivered", "told": SINCE, "try": 1}}}},
        # Another machine's Owner: its marks are the PR's, its wake is no session here. Sorted after 1's, so its
        # older re-request of rev1 is read last.
        ("Owner", conv(1, 4)): {"prs": {u(1): {"wake": {"key": "k0", "at": 1}, "rerequested": {"rev1": "0000000",
                                                                                              "rev2": HEAD}}}},
        ("Owner", conv(2, 1)): {"prs": {u(2): {"ci": ci(2, 1)}}},
        ("Owner", conv(3, 1)): {"prs": {u(3): {"close": {"result": "delivered", "told": SINCE, "try": 1}}}},
        **{("Owner", conv(11, k)): {"prs": {u(11): {"close": {"result": result, "why": "w", "try": tried,
                                                             "told": wakes.iso(now - 3000)}}}}
           for k, result, tried in ((1, "unknown", 1), (2, "delivered", 1), (5, "unknown", 3))},
    }
    return {key: json.loads(json.dumps(state)) for key, state in old.items()}


def rows(objects):
    return [{"service_name": service, "service_key": key, "key": name, "value_utf8": json.dumps(value)}
            for (service, key), state in objects.items() for name, value in state.items()]


class Admin(BaseHTTPRequestHandler):
    def do_POST(self):
        self.server.queries.append((self.path, json.loads(self.rfile.read(int(self.headers["content-length"])))))
        data = json.dumps({"rows": self.server.rows}).encode()
        self.send_response(200)
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


class Cutover(Wakes):
    """A scratch state root and HOME, a stub launchctl whose print finds the job loaded once <dir>/loaded exists, and
    /Library/LaunchDaemons at <dir>/daemons."""

    def setUp(self):
        super().setUp()
        self.home, self.bin, self.daemons = (self.dir / name for name in ("home", "bin", "daemons"))
        for folder in (self.home, self.bin, self.daemons):
            folder.mkdir()
        launchctl = self.bin / "launchctl"
        launchctl.write_text(f'#!/bin/sh\necho "$*" >>"{self.dir}/launchctl.log"\n'
                             f'[ "$1" = print ] && [ -e "{self.dir}/print-fails" ] && {{ echo "Bad request." >&2; exit 5; }}\n'
                             f'[ "$1" = print ] && [ "${{2##*/}}" = {LABEL} ] && [ -e "{self.dir}/loaded" ] && exit 0\n'
                             "exit 113\n")
        launchctl.chmod(0o755)

    def admin(self, objects, extra=()):
        server = ThreadingHTTPServer(("127.0.0.1", 0), Admin)
        server.rows, server.queries = rows(objects) + list(extra), []
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server, f"http://127.0.0.1:{server.server_port}"

    def cutover(self, admin):
        """The script run as make install runs it, on the system python3."""
        code = (f"import sys; sys.path.insert(0, {str(SCRIPT.parent)!r}); import restate_cutover as c; "
                f"c.LAUNCH_DAEMONS = c.Path({str(self.daemons)!r}); sys.exit(c.main(sys.argv[1:]))")
        env = dict(os.environ, HOME=str(self.home), PATH=f"{self.bin}:{os.environ['PATH']}", COS_RESTATE_ADMIN=admin)
        return subprocess.run(["python3", "-c", code], capture_output=True, text=True, env=env, cwd=self.dir,
                              stdin=subprocess.DEVNULL, timeout=120)

    def launchctl(self):
        log = self.dir / "launchctl.log"
        return log.read_text().splitlines() if log.exists() else []

    def db(self):
        return wakes.db_path()


class ImportTests(Cutover, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.machine_json(person=ME)
        self.old = fixture(self.t)
        bad = {"service_name": "PR", "service_key": URL.format(1), "key": "junk", "value_utf8": "{not json"}
        self.server, self.url = self.admin(self.old, [bad])
        with wakes.write() as tx:  # what a hook or this cos's loop wrote before the cutover ran
            tx.put("PR", URL.format(8), {"subscribers": [stored(8, 1, worktree="/hook")], "owner": conv(8, 1)})
            self.newer = dict(last(10), read_at=NEWER)
            tx.put("PR", URL.format(10), {"subscribers": [stored(10, 2)], "last": self.newer, "due": 5})
            tx.put("Branch", "o/r feat-a", {"subscribers": [stored(9, 3)], "due": 5})
            tx.put("Branch", "o/r feat-b", {"subscribers": [stored(12, 1)], "due": 5})
            tx.put("Branch", "o/r feat-d", {"pr": {"url": URL.format(2), "at": int(self.t)}})
        self.before = time.time()
        self.done = self.cutover(self.url)
        self.after = time.time()

    def test_it_carries_this_machines_pr_branch_and_owner_state_and_marks_the_import(self):
        self.assertEqual((self.done.returncode, self.done.stderr), (0, ""), self.done.stdout)
        self.assertEqual([(path, q["query"].split()[0], "FROM state" in q["query"]) for path, q in self.server.queries],
                         [("/query", "SELECT", True)], "one read")
        self.assertEqual(self.launchctl(), [], "an admin that answers is all it asks")
        got, u = wakes.read(), URL.format
        old = self.old[("PR", u(1))]
        one = dict(got[("PR", u(1))])
        due = one.pop("pending").pop("due")
        self.assertTrue(self.before + 600 <= due <= self.after + 600, "its ack timer armed an ack delay on")
        self.assertEqual(one, {
            "subscribers": [stored(1, 1, cwd="/w/1/1"), stored(1, 2), stored(1, 3, status="offline",
                                                                             offline={"why": "no ack", "at": SINCE})],
            "owner": conv(1, 1), "due": 0, **{k: old[k] for k in ("wake", "delivered", "last", "no_checks", "acks",
                                                                  "decisions", "ready", "notified")},
            "sessions": {conv(1, 1): {"wake": self.old[("Owner", conv(1, 1))]["prs"][u(1)]["wake"], "ci": ci(1, 1)}},
            "rerequested": {"rev1": HEAD, "rev2": HEAD},
            "popped": {"0000000": "2026-11-30T00:00:00Z", HEAD: "2026-12-02T00:00:00Z"}})
        two = got[("PR", u(2))]
        self.assertEqual((two["pending"], two["sessions"], two["subscribers"], two["due"]),
                         (dict(self.old[("PR", u(2))]["pending"], next=f"{ME}/s2"), {conv(2, 1): {"ci": ci(2, 1)}},
                          [stored(2, 1), stored(2, 2)], 0), "an offer in flight is made again")
        five = got[("PR", u(5))]
        self.assertEqual((five["subscribers"], "owner" in five), ([stored(5, 2)], False))
        due = five["pending"].pop("due")
        self.assertTrue(self.before <= due <= self.after, "a wake another machine holds is handed on at once")
        self.assertEqual(five["pending"], self.old[("PR", u(5))]["pending"])
        six = got[("PR", u(6))]["pending"]
        self.assertEqual((six["phase"], six["tried"], self.before + 600 <= six["due"] <= self.after + 600),
                         ("delivered", [], True), "a pending with no phase was delivered")
        self.assertNotIn("pending", got[("PR", u(7))], "a pending with no wake of its key")
        self.assertEqual(got[("PR", u(7))]["delivered"], {"k7": conv(7, 1)}, "so the first read offers it again")
        self.assertEqual(got[("PR", u(8))], {"subscribers": [stored(8, 1, worktree="/hook"), stored(8, 3)],
                                             "owner": conv(8, 1), "due": 0, "last": self.old[("PR", u(8))]["last"]},
                         "a doc wakes.db holds keeps its entries and fields and gains the rest")
        self.assertEqual(got[("PR", u(10))], {"subscribers": [stored(10, 2), stored(10, 1)],
                                              "last": self.newer, "due": 5, "acks": [{"key": "k10"}],
                                              "delivered": {"k10": conv(10, 1)}},
                         "one with a read of its own gains no read's field, and its wake is offered again")
        eleven = got[("PR", u(11))]
        again = eleven["telling"].pop(conv(11, 1))
        self.assertTrue(self.before - 1 <= prstate.epoch(again) <= self.after,
                        "the end notice of a close left unfinished goes again at the first pass")
        told = self.old[("PR", u(11))]["told"][conv(11, 1)]
        self.assertEqual(eleven, {
            "subscribers": [stored(11, k) for k in (1, 2, 3, 5)],
            **{k: self.old[("PR", u(11))][k] for k in ("last", "telling", "acks")}, "due": 0,
            "told": {conv(11, k): told for k in (2, 5)}},
            "an end under a week old ends once each entry is told, read until then")
        self.assertEqual({key for key in got if key[0] == "PR"}, {("PR", u(n)) for n in (1, 2, 5, 6, 7, 8, 10, 11)})
        self.assertEqual({key: doc for key, doc in got.items() if key[0] == "Branch"}, {
            ("Branch", "o/r feat-a"): {"subscribers": [stored(9, 3), stored(9, 1, push={"sha": "c" * 7,
                                                                                         "at": int(self.t) - 60})],
                                       "due": 5},
            ("Branch", "o/r feat-b"): dict(self.old[("Branch", "o/r feat-b")], subscribers=[stored(12, 1)], due=5),
            ("Branch", "o/r feat-d"): {"pr": {"url": u(2), "at": int(self.t)}}})
        marker = got[("Cutover", "restate")]
        self.assertEqual((marker["admin"], marker["person"], marker["imported"], marker["skipped"]), (
            self.url, ME,
            {"prs": 7, "entries": 14, "sessions": 2, "reoffered": 1, "armed": 2, "handed_on": 1, "ends": 1,
             "closes": 1, "branches": 3, "pointers": 1, "merged": 5},
            {"ended": 1, "elsewhere": 1, "other_machine": 5, "no_machine": 1, "unreadable": 2, "stale": 1,
             "bare_branches": 1, "owners": 1}))
        self.assertTrue(self.before - 1 <= prstate.epoch(marker["at"]) <= self.after)
        self.assertEqual(self.done.stdout.splitlines(), [
            f"restate_cutover: read 10 PR, 4 Branch and 7 Owner objects from {self.url}",
            f"restate_cutover: imported into {self.db()}: prs=7 entries=14 sessions=2 reoffered=1 armed=2 handed_on=1 "
            "ends=1 closes=1 branches=3 pointers=1 merged=5",
            "restate_cutover: skipped: ended=1 elsewhere=1 other_machine=5 no_machine=1 unreadable=2 stale=1 "
            "bare_branches=1 owners=1",
            f"restate_cutover: not carried, no entry of this machine: {u(4)} ({OTHER}, none)"])

    def test_the_stop_gate_still_owes_the_held_wake(self):
        self.assertEqual(wakes.stop(conv(1, 1), [])["owed"],
                         [{"pr": URL.format(1), "key": last(1)["wake_key"], "flags": last(1)["flags"]}])

    def test_the_first_passes_end_each_imported_wake(self):
        for n, k in ((1, 2), (2, 1), (5, 2)):
            self.live(n, k)
        self.t = self.after
        self.run_pass()
        offered = self.deliveries(2)
        self.assertEqual([r["request"]["conv"] for r in offered], [conv(2, 1)], "the offer in flight is made again")
        self.assertEqual(offered[0]["request"]["packet"].split("\n")[:3], ["WAKE 2", prstate.round_line(2), "body"])
        self.assertIn(f"Next if you don't answer: {ME}/s2.", offered[0]["request"]["packet"])
        self.assertEqual((self.state(2)["owner"], self.state(2)["pending"]["phase"]), (conv(2, 1), "delivered"))
        self.assertEqual([r["request"]["conv"] for r in self.deliveries(5)], [conv(5, 2)])
        self.assertEqual(self.state(5)["owner"], conv(5, 2), "the wake another machine held is offered on")
        self.assertEqual(self.deliveries(1), [], "an armed ack timer waits its delay")
        self.t = self.state(1)["pending"]["due"] + 1
        self.run_pass()
        self.assertEqual([r["request"]["conv"] for r in self.deliveries(1)], [conv(1, 2)])
        self.assertEqual((self.statuses(1)[0], self.state(1)["owner"]), (("1", "offline", "no ack"), conv(1, 2)),
                         "past the ack delay the timer fires and offers the wake on")
        self.assertEqual(self.state(6)["missed"]["key"], last(6)["wake_key"], "with no one left, missed")
        self.assertEqual([r["request"]["conv"] for r in self.deliveries(11)], [conv(11, 3), conv(11, 1)],
                         "the end notice still being told goes, and so does the one an unfinished close needs")
        self.assertEqual([(r["request"]["conv"], r["request"]["notice"], "close_idle" in r["request"])
                          for r in self.deliveries(11, close=True)], [(conv(11, 3), "gone", True), (conv(11, 1), "gone", True)],
                         "then each close, carrying how its notice went")

    def test_a_second_run_reads_and_writes_nothing(self):
        before = wakes.read()
        again = self.cutover(self.url)
        self.assertEqual((again.returncode, again.stderr), (0, ""))
        marker = before[("Cutover", "restate")]
        self.assertEqual(again.stdout, f"restate_cutover: {self.db()} holds the Restate import of {marker['at']}; "
                                       "nothing to do\n")
        self.assertEqual((len(self.server.queries), wakes.read()), (1, before))


class MergeTests(Cutover, unittest.TestCase):
    """A PR or branch Restate holds, merged over the doc wakes.db already holds for it."""

    def setUp(self):
        super().setUp()
        self.machine_json(person=ME)

    def imported(self, old, held=None):
        """wakes.read() once the cutover carried old, {(service, key): state}, over held, {(kind, key): doc}."""
        with wakes.write() as tx:
            for (kind, key), doc in (held or {}).items():
                tx.put(kind, key, doc)
        done = self.cutover(self.admin(old)[1])
        self.assertEqual((done.returncode, done.stderr), (0, ""), done.stdout)
        self.t = max(self.t, time.time())  # a pass runs after the cutover, never before the times it stamped
        return wakes.read()

    def test_each_record_of_both_stays_so_a_reject_still_refuses_an_approve(self):
        u, other, third = URL.format(20), "bbbbbbb2", "ccccccc3"
        reject = {"sha": HEAD, "verdict": "reject", "reason": "no", "at": SINCE, "told": f"{ME}/s1"}
        unheard = {"sha": other, "verdict": "reject", "reason": "no one", "at": SINCE, "told": None}
        note = {"sha": HEAD, "verdict": "note", "reason": "n", "at": NEWER, "told": None}
        # A verdict at a sha the other store holds one at too: the first stands, but never an approve over a reject.
        approve_after = {"sha": other, "verdict": "approve", "reason": "", "at": NEWER, "told": None}
        approve_before = {"sha": third, "verdict": "approve", "reason": "", "at": SINCE, "told": None}
        reject_after = {"sha": third, "verdict": "reject", "reason": "no", "at": NEWER, "told": ""}

        def acked(key, at):
            return {"key": key, "conv": conv(20, 1), "reason": "r", "ask": False, "popped": None, "at": at}
        got = self.imported({
            ("PR", u): {"subscribers": [entry(20, 1), entry(20, 2)], "last": last(20),
                        "decisions": [reject, unheard, approve_before],
                        "acks": [acked("k1", SINCE)], "rerequested": {"rev1": HEAD, "rev2": other},
                        "popped": {HEAD: SINCE}, "notified": {HEAD: True}},
            ("Owner", conv(20, 1)): {"prs": {u: {"ci": ci(20, 1)}}}},
            {("PR", u): {"subscribers": [stored(20, 1)], "last": dict(last(20), read_at=NEWER),
                         "decisions": [note, approve_after, reject_after],
                         "acks": [acked("k2", NEWER)], "sessions": {conv(20, 2): {"wake": {"key": "k2", "at": 2}}},
                         "rerequested": {"rev1": other, "rev3": other}, "popped": {other: NEWER},
                         "notified": {other: True}}})[("PR", u)]
        self.assertEqual(got["decisions"], [reject, dict(unheard, told=""), note, reject_after],
                         "Restate's null told is a reject that reached no one: no pass sends it again")
        self.assertEqual(got["acks"], [acked("k1", SINCE), acked("k2", NEWER)])
        self.assertEqual(got["sessions"], {conv(20, 1): {"ci": ci(20, 1)}, conv(20, 2): {"wake": {"key": "k2", "at": 2}}})
        self.assertEqual((got["rerequested"], got["popped"], got["notified"]),
                         ({"rev1": HEAD, "rev2": other, "rev3": other}, {HEAD: SINCE, other: NEWER},
                          {HEAD: True, other: True}), "a re-request at the head stands over an older one")
        self.assertEqual(wakes.decide(u, HEAD, "approve", "", self.fx, self.t)["recorded"], False)
        self.run_pass()
        self.assertEqual(self.fx.log, [])

    def test_the_newer_read_stands_a_merge_is_never_undone_and_restates_owner_stays(self):
        u = URL.format
        found_merged = dict(pr_state(21, state="MERGED", flags=()), read_at=NEWER)
        got = self.imported({
            ("PR", u(21)): {"subscribers": [entry(21, 1)], "last": found_merged},
            ("PR", u(22)): {"subscribers": [entry(22, 1)], "last": dict(last(22), read_at=NEWER)},
            ("PR", u(23)): {"subscribers": [entry(23, 1)], "last": last(23), "owner": conv(23, 1)},
            ("PR", u(24)): {"subscribers": [entry(24, 1)], "last": last(24), "owner": conv(24, 1)},
            ("PR", u(29)): {"subscribers": [entry(29, 1)], "last": dict(last(29), read_at=NEWER)}},
            {("PR", u(21)): {"subscribers": [stored(21, 2)], "last": last(21), "due": 5},
             ("PR", u(22)): {"subscribers": [stored(22, 2)], "due": 5,
                             "last": dict(pr_state(22, state="MERGED", flags=()), read_at=SINCE)},
             ("PR", u(23)): {"subscribers": [stored(23, 2)], "last": dict(last(23), read_at=NEWER), "due": 5},
             ("PR", u(24)): {"subscribers": [stored(24, 1, status="declined")], "last": dict(last(24), read_at=NEWER),
                             "due": 5},
             ("PR", u(29)): {"subscribers": [stored(29, 2)], "last": last(29), "due": 5, "pending": pending(29, 2),
                             "delivered": {last(29)["wake_key"]: conv(29, 2), "k29": conv(29, 2)}}})
        self.assertEqual(got[("PR", u(21))]["last"], found_merged, "Restate's read is newer")
        self.assertEqual(got[("PR", u(22))]["last"]["state"], "MERGED", "an open read never undoes a merge, newer or not")
        self.assertEqual(got[("PR", u(23))]["owner"], conv(23, 1), "Restate's owner, while wakes.db's doc names none")
        self.assertNotIn("owner", got[("PR", u(24))], "unless wakes.db's doc declined it")
        self.assertEqual((got[("PR", u(29))].get("pending"), got[("PR", u(29))]["delivered"]), (None, {"k29": conv(29, 2)}),
                         "the wake of the older read's pending, which goes, is offered again")

    def test_an_ended_pr_keeps_its_decisions_and_acks_so_a_reopen_at_its_head_refuses_an_approve(self):
        u, at = URL.format(25), wakes.iso(self.t - 60)
        reject = {"sha": HEAD, "verdict": "reject", "reason": "no", "at": SINCE, "told": f"{ME}/s1"}
        acked = {"key": "k25", "conv": conv(25, 1), "reason": "r", "ask": False, "popped": None, "at": SINCE}
        got = self.imported({
            ("PR", u): {"subscribers": [entry(25, 1)], "last": dict(pr_state(25, state="CLOSED", flags=()), read_at=at),
                        "ended": {"at": at}, "told": {conv(25, 1): at}, "decisions": [reject], "acks": [acked]},
            ("Owner", conv(25, 1)): {"prs": {u: {"close": {"result": "delivered", "told": at, "try": 1}}}}})[("PR", u)]
        self.assertEqual((got["decisions"], got["acks"], got["ended"], got["told"]),
                         ([reject], [acked], {"at": at}, {conv(25, 1): at}))
        self.run_pass({u: pr_facts(25)})
        self.assertEqual(wakes.decide(u, HEAD, "approve", "", self.fx, self.t)["recorded"], False)

    def test_the_end_reaches_each_entry_of_both_once(self):
        u, recent = URL.format, wakes.iso(self.t - 60)

        def merged(n, at):
            return dict(pr_state(n, state="MERGED", flags=()), read_at=at)
        got = self.imported({
            # Restate read 26 open before wakes.db read it merged and told its own entry.
            ("PR", u(26)): {"subscribers": [entry(26, 1)], "last": last(26)},
            # Restate still tells 27's entry 2, and wakes.db told its entry 1.
            ("PR", u(27)): {"subscribers": [entry(27, 2)], "last": merged(27, SINCE), "telling": {conv(27, 2): recent}}},
            {("PR", u(26)): {"subscribers": [stored(26, 2)], "last": merged(26, NEWER), "ended": {"at": NEWER},
                             "told": {conv(26, 2): NEWER}},
             ("PR", u(27)): {"subscribers": [stored(27, 1)], "last": merged(27, NEWER), "ended": {"at": NEWER},
                             "told": {conv(27, 1): NEWER}}})
        self.assertEqual([(sorted(got[("PR", u(n))]["telling"]), got[("PR", u(n))]["told"], got[("PR", u(n))]["due"],
                           "ended" in got[("PR", u(n))]) for n in (26, 27)],
                         [([conv(26, 1)], {conv(26, 2): NEWER}, 0, False),
                          ([conv(27, 2)], {conv(27, 1): NEWER}, 0, False)], "an entry not yet told keeps the PR open")
        self.live(26, 1)
        self.live(27, 2)
        self.run_pass()
        self.assertEqual([r["request"]["conv"] for n in (26, 27) for r in self.deliveries(n)], [conv(26, 1), conv(27, 2)],
                         "each entry not yet told gets its end notice, and no other")
        self.assertEqual([sorted(self.state(n)["told"]) for n in (26, 27) if self.state(n).get("ended")],
                         [[conv(26, 1), conv(26, 2)], [conv(27, 1), conv(27, 2)]], "then the PR ends")

    def test_a_decline_naming_no_machine_stays_for_a_conversation_this_machine_pushed_from(self):
        u = URL.format(28)
        got = self.imported({
            ("PR", u): {"subscribers": [dict(entry(28, 1), person="", address="", status="declined")], "last": last(28)},
            ("Branch", "o/r feat"): {"subscribers": [entry(28, 1, push={"sha": HEAD, "at": int(self.t) - 60})]}})
        self.assertEqual([(s["conv"], s["status"]) for s in wakes.subscribers(got[("PR", u)])], [(conv(28, 1), "declined")])
        self.live(28, 1)
        self.run_pass({"https://github.com/o/r/tree/feat": pr_facts(28)})
        self.run_pass({u: pr_facts(28)})
        self.assertEqual(self.deliveries(28), [], "the push its branch carries to the PR wakes no session that declined it")


class NoPersonTests(Cutover, unittest.TestCase):
    def test_a_machine_json_with_no_person_writes_nothing(self):
        self.machine_json()
        _, url = self.admin(fixture(self.t))
        done = self.cutover(url)
        self.assertEqual((done.returncode, done.stdout), (1, ""))
        self.assertEqual(done.stderr, f"restate_cutover: {self.dir / 'state' / 'machine.json'} names no Reason person, "
                                      "so this machine's entries cannot be told apart: run cos machine --write, then "
                                      "make install again\n")
        self.assertFalse(self.db().exists())


class NoAdminTests(Cutover, unittest.TestCase):
    def refused(self, ran):
        done = self.cutover(CLOSED)
        self.assertEqual((done.returncode, done.stdout), (1, ""))
        self.assertRegex(done.stderr, rf"^restate_cutover: {re.escape(CLOSED)}/query gave no state \(.+\), yet "
                                      rf"{re.escape(ran)} and {re.escape(str(self.db()))} holds no import: "
                                      r"start restate-server on its data dir, then run make install again\n$")
        self.assertFalse(self.db().exists())

    def test_restate_never_ran_here(self):
        done = self.cutover(CLOSED)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertRegex(done.stdout, rf"^restate_cutover: no Restate ran here \({re.escape(CLOSED)}/query: .+\); nothing to "
                                      r"import\n$")
        self.assertEqual(self.launchctl(), [f"print gui/{os.getuid()}/{LABEL}", f"print system/{LABEL}"])
        self.assertFalse(self.db().exists())

    def test_restate_never_ran_on_a_mac_with_no_screen_login(self):
        # launchctl has no gui domain for this user (exit 112) and no system job (113).
        launchctl = self.bin / "launchctl"
        launchctl.write_text(launchctl.read_text().replace("exit 113\n", 'case $2 in gui/*) echo "Could not find domain '
                                                                           'for port identifier" >&2; exit 112;; esac\n'
                                                                           "exit 113\n"))
        self.test_restate_never_ran_here()

    def test_its_launchd_job_loaded(self):
        (self.dir / "loaded").touch()
        self.refused(f"Restate ran here (launchd has gui/{os.getuid()}/{LABEL} loaded)")

    def test_launchctl_that_cannot_say_whether_its_job_is_loaded(self):
        (self.dir / "print-fails").touch()
        self.refused(f"whether Restate ran here is unknown (`launchctl print gui/{os.getuid()}/{LABEL}` exited 5: Bad "
                     "request.)")

    def test_its_data_dir_present(self):
        data = self.dir / "state" / ".restate"
        data.mkdir(parents=True)
        self.refused(f"Restate ran here (its data dir {data} is present)")

    def test_the_data_dir_its_plist_names_present(self):
        for folder in (self.home / "Library/LaunchAgents", self.daemons):
            data = self.dir / folder.name / ".restate"
            data.mkdir(parents=True)
            folder.mkdir(parents=True, exist_ok=True)
            (folder / f"{LABEL}.plist").write_bytes(plistlib.dumps({"EnvironmentVariables": {
                "RESTATE_BASE_DIR": str(data)}}))
            self.refused(f"Restate ran here (its data dir {data} is present)")
            (folder / f"{LABEL}.plist").unlink()

    def test_the_import_already_in_wakes_db(self):
        (self.dir / "loaded").touch()
        with wakes.write() as tx:
            tx.put("Cutover", "restate", {"at": SINCE})
        done = self.cutover(CLOSED)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertEqual(done.stdout, f"restate_cutover: {self.db()} holds the Restate import of {SINCE}; nothing to do\n")


if __name__ == "__main__":
    unittest.main()
