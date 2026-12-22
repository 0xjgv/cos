import concurrent.futures
import contextlib
import io
import json
import os
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wake_harness import ROOT, THREAD, URL, Wakes, after_do, conv, footer, pr_facts, sub  # noqa: E402

sys.path.insert(0, str(ROOT))
import rules  # noqa: E402
import rules_histories as histories  # noqa: E402
import wakes  # noqa: E402
from cos import cli  # noqa: E402

PR3 = URL.format(3)
USAGE = "usage: cos set <scope> <key> [<value>] [--for <duration>]"
BOTH = ("conflict", "review-threads")


class Ruled(Wakes):
    """The Wakes harness with cos set and cos rules run in this process on its clock and wakes.db, by session ME."""
    ME = "claude-code:me"

    def setUp(self):
        super().setUp()
        self.t = float(int(self.t))
        for patch in (mock.patch.object(time, "time", lambda: self.t),
                      mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": "me"})):
            patch.start()
            self.addCleanup(patch.stop)
        for key in ("CODEX_THREAD_ID", "ANTIGRAVITY_CONVERSATION_ID"):
            os.environ.pop(key, None)

    def cos(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(list(args))
        return code, out.getvalue(), err.getvalue()

    def set(self, *args):
        code, out, err = self.cos("set", *args)
        self.assertEqual((code, err), (0, ""), args)
        return out

    def listed(self, *args):
        code, out, err = self.cos("rules", *args)
        self.assertEqual((code, err), (0, ""), args)
        return out.splitlines()


class CommandTests(Ruled, unittest.TestCase):
    def test_a_rule_at_each_scope_comes_back_and_the_narrowest_holds_for_a_pr_per_key(self):
        at = wakes.iso(self.t)
        self.assertEqual(self.listed(), ["no rules"])
        self.assertEqual(self.set("*", "note", "for", "all"), "set * note\n")
        self.set("O/*", "note", "for the owner")
        self.set("o/R", "kinds", "-pr-comments")
        with mock.patch.dict(os.environ):
            del os.environ["CLAUDE_CODE_SESSION_ID"]
            self.set("https://github.com/O/r/pull/3/files", "note", "-v is for this PR")
        tail = f"(no expiry; set {at} by {self.ME})"
        self.assertEqual(self.listed(), [
            f"* note: for all {tail}", f"o/* note: for the owner {tail}", f"o/r kinds: -pr-comments {tail}",
            f"o/r#3 note: -v is for this PR (no expiry; set {at} by shell)"])
        for url, want in ((PR3, "note: -v is for this PR (from o/r#3; no expiry; set {at} by shell)"),
                          (URL.format(33), "note: for the owner (from o/*; no expiry; set {at} by {me})"),
                          ("https://github.com/x/r/pull/3", "note: for all (from *; no expiry; set {at} by {me})")):
            self.assertEqual(self.listed(url)[0], want.format(at=at, me=self.ME))
        self.assertEqual([self.listed(u)[1].split(" (")[0] for u in (PR3, "https://github.com/o/r2/pull/3")],
                         ["kinds: -pr-comments", "kinds: no rule"])
        self.assertEqual(self.set("o/r#3", "note"), "removed o/r#3 note\n")
        self.assertEqual(self.set("o/r#3", "note"), "o/r#3 holds no note rule\n")
        self.assertIn("(from o/*; ", self.listed(PR3)[0], "the wider rule holds again")

    def test_a_rule_set_for_two_hours_holds_until_they_pass(self):
        self.set("o/r", "note", "soon gone", "--for", "02h")
        until = wakes.iso(self.t + 7200)
        self.t += 7199
        self.assertIn(f"(until {until}; ", self.listed()[0])
        self.assertIn("note: soon gone (from o/r; ", self.listed(PR3)[0])
        self.t += 1
        self.assertEqual((self.listed(), self.listed(PR3)[0]), (["no rules"], "note: no rule"))
        self.assertIn("o/r", wakes.read_rules(), "every read ignores it while it is stored")
        self.set("o/x", "note", "later")
        self.assertEqual(list(wakes.read_rules()), ["o/x"], "the next cos set drops it")

    def test_bad_input_writes_nothing_and_exits_2_with_the_usage_line(self):
        self.set("o/r", "note", "kept")
        before = wakes.read()
        bad = [(), ("o/r",), ("o/r", "stop", "x"), ("o/r", "nope"),
               *(("o/r", "pause", value) for value in ("x", "ON", "on off", "")), ("o/r", "pause", "--for", "2h"),
               *(("o/r", "bots", value) for value in ("", "a, b", "a,,b", "-a", "a[bot]", "a/b", "x" * 40, "a\n")),
               *((scope, "note", "x") for scope in ("o", "o/", "/r", "*/r", "o/*#3", "o/r#", "o/r#0", "o/r#x", "o/..",
                                                    "o/r/s", "", "https://github.com/o/r",
                                                    "https://github.com/o/r/compare/main...b#l/t")),
               *(("o/r", "kinds", value) for value in ("-nope", "review-threads", "-review-threads,pr-comments",
                                                       "-review-threads,", "-", "")),
               *(("o/r", "note", "x", "--for", *d) for d in ((), ("2",), ("h",), ("2w",), ("0h",), ("-2h",), ("2h", "--for", "2h"))),
               ("o/r", "note", "--for", "2h"), ("o/r", "note", ""), ("o/r", "note", " "),
               *(("o/r", "note", f"a{c}b") for c in ("\n", "\x1b[2J", "\u061c", "\udcff"))]
        for args in bad:
            code, out, err = self.cos("set", *args)
            self.assertEqual((code, out, err.splitlines()[-1]), (2, "", USAGE), args)
            self.assertTrue(err.isascii() and err.replace("\n", "").isprintable(), err)
        for args in (("o/r",), (PR3, "x")):
            self.assertEqual(self.cos("rules", *args), (2, "", "usage: cos rules [<PR url>]\n"))
        self.assertEqual(wakes.read(), before)

    def test_a_store_that_cannot_be_written_or_read_exits_1_naming_the_cause(self):
        wakes.db_path().parent.mkdir(parents=True, exist_ok=True)
        wakes.db_path().write_text("not a database\n" * 100)
        for args in (("set", "o/r", "note", "x"), ("rules",)):
            code, out, err = self.cos(*args)
            self.assertEqual((code, out), (1, ""), args)
            self.assertEqual(err, f"cos {args[0]}: {wakes.db_path()}: file is not a database\n")

    def test_many_cos_set_at_once_lose_no_rule(self):
        code = f"import sys; sys.path.insert(0, {str(ROOT)!r}); from cos import cli; sys.exit(cli.main(sys.argv[1:]))"

        def run(n):
            return subprocess.run([sys.executable, "-c", code, "set", f"o/r#{n}", "note", f"n{n}"], capture_output=True,
                                  text=True)
        with concurrent.futures.ThreadPoolExecutor(8) as pool:
            got = list(pool.map(run, range(1, 17)))
        self.assertEqual([r.stderr for r in got if r.returncode], [])
        self.assertEqual({s: r["note"]["value"] for s, r in wakes.read_rules().items()},
                         {f"o/r#{n}": f"n{n}" for n in range(1, 17)})

    def test_a_set_whose_row_changes_before_its_write_keeps_the_other_rule(self):
        # The other writer lands after this cos set parsed its arguments: it reads the row under the write's own lock.
        parse = cli.rule_book.parse

        def raced(args):
            got = parse(args)
            with wakes.editing(*rules.ROW) as doc:
                rules.put(doc, "o/x", "note", {"value": "other", "expires": None, "by": "shell", "at": "t"}, self.t)
            return got
        with mock.patch.object(cli.rule_book, "parse", raced):
            self.set("o/r", "note", "mine")
        self.assertEqual(sorted(wakes.read_rules()), ["o/r", "o/x"])

    def test_a_stored_value_not_printable_is_escaped(self):
        with wakes.editing(*rules.ROW) as doc:
            rules.put(doc, "*", "note", {"value": "x\n\x1b[2J\u061c", "expires": None, "by": "shell", "at": "t"}, self.t)
        self.assertEqual(self.listed(), [json.dumps("* note: x\n\x1b[2J\u061c (no expiry; set t by shell)")])
        self.assertEqual(rules.note_line(wakes.read_rules(), PR3, self.t), 'note: "x\\n\\u001b[2J\\u061c"')


class NoteTests(Ruled, unittest.TestCase):
    def test_a_wake_in_scope_carries_the_note_before_the_footer_and_one_out_of_scope_none(self):
        self.set("o/r#801", "note", "keep the diff small")
        for n in (801, 802):
            self.subscribe(n, 1, 2)
            self.observe(n)
        self.assertEqual(after_do(self.sends(801)[0]), ["note: keep the diff small", *footer("a801/s2")])
        self.assertEqual(after_do(self.sends(802)[0]), footer("a802/s2"))

    def test_the_note_is_read_at_the_send_and_a_changed_one_sends_nothing(self):
        self.set("*", "note", "first")
        self.live(803, 1)
        self.call_subscribe(803, sub(803, 1))
        def noted(*args, send=wakes.offer_wake):
            self.set("*", "note", "second")
            send(*args)
        with mock.patch.object(wakes, "offer_wake", noted):
            self.observe(803)
        self.assertEqual([e.split("\n").count("note: second") for e in self.sends(803)], [1])
        self.set("*", "note", "third")
        self.observe(803)
        self.later(60)
        self.assertEqual(len(self.sends(803)), 1)
        request = self.deliveries(803)[0]["request"]
        self.assertEqual(request["same"], f"{URL.format(803)} {self.state(803)['last']['wake_key']}",
                         "what off-Reason items key on")

    def test_a_replay_carries_the_note_its_pr_has_now(self):
        for n in (804, 805):
            self.call_subscribe(n, sub(n, 1))
            self.observe(n)
            self.assertIn("missed", self.state(n))
        self.set("o/r#804", "note", "read the brief again")
        [(_, with_note)] = self.session(804, 1, True)
        [(_, without)] = self.session(805, 1, True)
        self.assertEqual((after_do(with_note), after_do(without)), (["note: read the brief again", *footer()], footer()))


class KindsTests(Ruled, unittest.TestCase):
    ACK_S = "600"

    def headers(self, n):
        return [e.split("\n")[0].split(" ")[3] for e in self.sends(n)]

    def held(self, n):
        """The flags of the wake session 1 of PR n owns, was delivered and has an ack timer on, else None."""
        doc, me = self.state(n), conv(n, 1)
        if not wakes.held(doc, me):
            return None
        pending = doc["pending"]
        self.assertEqual((self.mine(n, 1)["wake"]["key"], pending["due"] > self.t), (pending["key"], True))
        return wakes.prstate.key_flags(pending["key"])

    def test_a_pr_with_a_dropped_kind_alone_wakes_resumes_and_pops_up_nobody(self):
        self.set("o/r#811", "kinds", "-review-threads")
        for n in (811, 812):
            self.call_subscribe(n, sub(n, 1))
            self.fx.resumable.add(conv(n, 1))
            self.observe(n, flags=("review-threads",))
        self.assertEqual((self.fx.requests[0]["request"]["conv"], len(self.fx.requests)), (conv(812, 1), 1))
        self.assertEqual((self.sends(811), {"pending", "missed"} & set(self.state(811))), ([], set()))
        self.assertEqual(self.held(812), ["review-threads"])

    def test_a_pr_with_a_conflict_too_gets_one_wake_that_names_the_conflict_alone(self):
        self.set("o/r", "kinds", "-review-threads")
        self.subscribe(813, 1)
        for _ in range(2):
            self.observe(813, flags=BOTH)
        [text] = self.sends(813)
        self.assertEqual(self.headers(813), ["conflict"])
        self.assertIn("\ndo: merge main in and resolve the conflicts; push once", text)
        self.assertNotIn("thread", text)
        self.assertEqual(self.held(813), ["conflict"])
        self.assertTrue(self.ack(813, 1)["acked"])
        self.assertIsNone(self.held(813))

    def test_a_delivered_wake_a_rule_silences_times_out_on_no_one_and_the_kinds_left_wake_its_session_once(self):
        for n in (814, 815):
            self.subscribe(n, 1)
        self.observe(814, flags=("review-threads",))
        self.observe(815, flags=BOTH)
        self.assertEqual((self.held(814), self.held(815)), (["review-threads"], list(BOTH)))
        self.assertEqual([self.state(n)["pending"]["due"] for n in (814, 815)], [self.t + 600] * 2)
        self.set("*", "kinds", "-review-threads")
        self.later(600)
        self.assertEqual([self.statuses(n)[0][1] for n in (814, 815)], ["active"] * 2, "its ack timer marks no one")
        for _ in range(2):
            self.observe(814, flags=("review-threads",))
            self.observe(815, flags=BOTH)
        self.assertEqual((self.headers(814), self.headers(815)),
                         (["review-threads"], ["conflict+review-threads", "conflict"]))

    def test_a_held_wake_a_rule_silences_is_replaced_once_though_the_kinds_left_woke_before(self):
        self.subscribe(826, 1)
        self.observe(826, flags=("conflict",))
        self.observe(826, flags=BOTH)
        self.set("o/r", "kinds", "-review-threads")
        for _ in range(3):
            self.observe(826, flags=BOTH)
        self.assertEqual(self.headers(826), ["conflict", "conflict+review-threads", "conflict"])
        self.assertEqual(self.held(826), ["conflict"], "the session still holds the conflict")
        # The rule's end leaves it held until a read replaces the wake.
        self.set("o/r", "kinds")
        self.assertEqual(self.held(826), ["conflict"])
        for _ in range(3):
            self.observe(826, flags=BOTH)
        self.assertEqual(self.headers(826)[3:], ["conflict+review-threads"])
        self.assertEqual(self.held(826), list(BOTH))

    def test_a_wake_a_resume_was_not_shown_comes_once_the_rule_ends_though_no_read_saw_the_rule(self):
        self.subscribe(828, 1)
        self.observe(828, flags=("review-threads",))
        self.later(600)
        self.assertEqual(self.statuses(828), [("1", "offline", "no ack")])
        self.set("o/r", "kinds", "-review-threads", "--for", "1m")
        self.assertEqual(self.session(828, 1, True), [])
        self.t += 60
        for _ in range(3):
            self.observe(828, flags=("review-threads",))
        self.assertEqual(len(self.deliveries(828)), 2)

    def test_a_wake_a_rule_kept_from_a_resume_goes_to_a_session_and_is_tried_again(self):
        for n, under in ((852, False), (853, True)):  # whether a read sees the rule
            self.subscribe(n, 1)
            self.observe(n, flags=("review-threads",))
            self.live(n, 1, False)
            self.later(600)
            self.assertIn("missed", self.state(n))
            self.set("o/r", "kinds", "-review-threads", "--for", "1m")
            self.live(n, 1)
            self.assertEqual(self.session(n, 1, True), [])
            if under:
                self.observe(n, flags=("review-threads",))
            self.t += 60
            self.fx.replies[conv(n, 1)] = "unknown"
            for _ in range(2):
                self.observe(n, flags=("review-threads",))
            self.fx.replies.clear()
            self.later(60)
            for _ in range(2):
                self.observe(n, flags=("review-threads",))
            self.assertEqual([r["reply"]["result"] for r in self.deliveries(n)], ["delivered", "unknown", "delivered"])
            self.assertEqual(self.state(n)["owner"], conv(n, 1))

    def test_the_wake_after_a_rule_shows_its_thread_as_the_last_read_has_it(self):
        self.subscribe(829, 1)
        self.observe(829, flags=("review-threads",))
        self.set("o/r", "kinds", "-review-threads")
        edited = {"flags": ("review-threads",), "threads": [dict(THREAD, body="leave the name alone")]}
        self.observe(829, **edited)
        self.set("o/r", "kinds")
        self.observe(829, **edited)
        self.observe(829, **edited)
        self.assertEqual(["leave the name alone" in e for e in self.sends(829)], [False, True])

    def test_a_kind_not_open_while_its_rule_held_is_not_sent_again_for_a_state_that_already_woke(self):
        self.subscribe(830, 1)
        self.observe(830, flags=("review-threads",))
        self.ack(830, 1)
        self.observe(830, flags=())
        self.set("o/r", "kinds", "-review-threads")
        self.observe(830, flags=())
        self.set("o/r", "kinds")
        for _ in range(2):
            self.observe(830, flags=("review-threads",))
        self.assertEqual(len(self.sends(830)), 1)

    def test_a_rule_that_changes_what_an_open_state_shows_sends_what_it_shows_once_though_it_was_answered(self):
        def reads(*sent):
            for _ in range(3):
                self.observe(832, flags=BOTH)
            self.assertEqual(self.headers(832), list(sent))
            self.ack(832, 1)
        self.subscribe(832, 1)
        for flags in (("conflict",), ("review-threads",)):  # each half woke it, and was answered
            self.observe(832, flags=flags)
            self.ack(832, 1)
        self.fx.log.clear()
        reads("conflict+review-threads")
        self.set("*", "kinds", "-conflict")
        reads("conflict+review-threads", "review-threads")
        self.set("o/r", "kinds", "-conflict,-review-threads", "--for", "2m")
        reads("conflict+review-threads", "review-threads")
        self.t += 120
        reads("conflict+review-threads", "review-threads", "review-threads")
        self.set("*", "kinds")
        reads("conflict+review-threads", "review-threads", "review-threads", "conflict+review-threads")

    def test_a_rule_forgets_no_delivery_it_does_not_touch(self):
        self.subscribe(833, 1, 2)
        self.observe(833, flags=("review-threads",))
        self.ack(833, 1)
        # A resume while a short rule holds: nothing was due it, and the answered wake stays answered.
        self.set("o/r", "kinds", "-review-threads", "--for", "1m")
        self.assertEqual(self.session(833, 2, True) + self.session(833, 1, True), [])
        self.t += 60
        self.observe(833, flags=("review-threads",))
        self.assertEqual(self.headers(833), ["review-threads"])
        # A dropped kind's wake still held while another, answered before, is open again.
        self.observe(833, flags=("ci-failed",))
        self.set("o/r", "kinds", "-ci-failed")
        for _ in range(2):
            self.observe(833, flags=("review-threads",))
        self.assertEqual(self.headers(833), ["review-threads", "ci-failed"])

    def test_each_replay_of_a_resume_reads_the_clock_of_its_own_write(self):
        for n in (835, 836):
            self.call_subscribe(n, sub(835, 1))
            self.observe(n, flags=("conflict",))
        self.set("*", "kinds", "-conflict")
        self.set("o/r", "kinds", "-pr-comments", "--for", "1m")
        replays = wakes.session(conv(835, 1), True)
        self.assertEqual(next(replays)[0], URL.format(835))
        self.t += 60
        self.assertEqual(list(replays), [], "the narrower rule ended between the two")

    def test_a_missed_wake_of_two_kinds_goes_once_after_a_rule_on_one_of_them_ends(self):
        self.observe(837, flags=BOTH)
        self.assertEqual(self.state(837)["missed"]["key"].split("/")[1], "conflict+review-threads")
        self.set("o/r", "kinds", "-conflict", "--for", "1m")
        with mock.patch.object(wakes.prstate, "SETTLE_MAX_S", 600):  # so this read holds the wake for what is left
            self.observe(837, flags=BOTH)
        self.t += 60
        self.subscribe(837, 1)  # it is offered the missed wake
        before = self.headers(837)
        for _ in range(3):
            self.observe(837, flags=BOTH)
        self.assertEqual((before, self.headers(837)), ([], ["conflict+review-threads"]))

    def test_a_wake_that_names_no_dropped_kind_waits_for_the_read_a_rule_changed(self):
        self.observe(841, flags=("conflict",))
        with mock.patch.object(wakes.prstate, "SETTLE_MAX_S", 600):  # the conflict's wake stays the missed one
            self.observe(841, flags=BOTH)
        self.set("o/r", "kinds", "-review-threads")
        self.subscribe(841, 1)
        before = self.headers(841)
        for _ in range(3):
            self.observe(841, flags=BOTH)
        self.assertEqual((before, self.headers(841)), ([], ["conflict"]))

    def test_after_a_rule_ends_a_wake_from_under_it_waits_for_the_read_and_times_out_on_no_one(self):
        # 842's owner holds the conflict's wake; 843's is missed, its session and its pop-up still to be reached.
        self.set("o/r", "kinds", "-review-threads", "--for", "5m")
        self.subscribe(842, 1, 2)
        self.call_subscribe(843, sub(843, 1))
        self.fx.failing.add("--notify")
        for n in (842, 843):
            self.observe(n, flags=BOTH)
        self.fx.failing.clear()
        self.assertEqual((self.held(842), self.state(843)["missed"]["key"].split("/")[1]), (["conflict"], "conflict"))
        before = len(self.popups(843))
        self.later(600)
        self.assertEqual((self.statuses(842)[0], len(self.popups(843)) - before), (("1", "active", None), 0))
        self.live(843, 1)
        self.assertEqual(self.session(843, 1, True), [])
        for n, sent in ((842, ["conflict", "conflict+review-threads"]), (843, ["conflict+review-threads"])):
            for _ in range(3):
                self.observe(n, flags=BOTH)
            self.assertEqual([h for h in self.headers(n) if h != "cos"], sent)  # "cos" starts a pop-up

    def test_a_held_wake_stays_held_and_timed_when_the_dropped_kind_closed_as_its_rule_ended(self):
        self.subscribe(846, 1, 2)
        self.set("o/r", "kinds", "-review-threads")
        self.observe(846, flags=BOTH)
        self.set("o/r", "kinds")
        for _ in range(2):
            self.observe(846, flags=("conflict",))
        self.assertEqual((self.headers(846), self.held(846)), (["conflict"], ["conflict"]))
        self.later(600)
        self.assertEqual([r["request"]["conv"] for r in self.deliveries(846)], [conv(846, k) for k in (1, 2)])

    def sent_to(self, n):
        return [int(r["request"]["conv"][-1]) for r in self.deliveries(n)]

    def closed_as_its_rule_ended(self, n, *ks):
        """PR n, its conflict's wake sent to the first of ks, its threads under a rule that is then removed."""
        self.set("o/r", "kinds", "-review-threads")
        self.subscribe(n, *ks)
        self.observe(n, flags=BOTH)

    def test_a_wake_goes_on_as_it_was_when_the_dropped_kind_closed_as_its_rule_ended(self):
        self.closed_as_its_rule_ended(847, 1)
        self.later(600)  # missed: its one session did not answer
        self.closed_as_its_rule_ended(848, 1, 2)
        self.fx.replies[conv(848, 2)] = "unknown"
        self.later(600)
        retry = self.state(848)["pending"]
        self.assertEqual(retry["phase"], "retry")
        self.fx.replies.clear()
        self.set("o/r", "kinds")
        for _ in range(3):
            for n in (847, 848):
                self.observe(n, flags=("conflict",))
        self.assertEqual((self.sent_to(847), self.state(847)["missed"]["key"].split("/")[1]), ([1], "conflict"))
        left = self.state(848)["pending"]
        self.assertEqual((left["phase"], left["to"], left["due"], self.sent_to(848)),
                         ("retry", conv(848, 2), retry["due"], [1, 2]), "the reads left its retry to its timer")
        self.later(retry["due"] - self.t - 1)
        self.assertEqual(self.sent_to(848), [1, 2])
        self.later(1)
        self.assertEqual(self.sent_to(848), [1, 2, 2], "its retry goes to the session that was not reached")
        self.assertEqual(self.state(848)["owner"], conv(848, 2))

    def test_a_wake_a_rule_makes_new_starts_over_with_every_subscriber(self):
        self.subscribe(849, 1, 2)
        self.observe(849, flags=BOTH)
        self.ack(849, 1)
        self.observe(849, flags=("conflict",))
        self.session(849, 1, False)
        self.assertEqual((self.held(849), self.state(849)["owner"]), (None, conv(849, 2)))
        self.session(849, 1, True)
        self.observe(849, flags=BOTH)
        self.set("o/r", "kinds", "-review-threads")
        self.observe(849, flags=BOTH)
        self.session(849, 2, False)
        self.assertEqual(self.sent_to(849), [1, 1, 2, 2, 1], "the conflict's new wake, handed to 1 as 2 ends")

    def test_a_missed_wake_can_still_be_answered_while_the_one_after_a_rule_settles(self):
        for n in (850, 851):
            self.subscribe(n, 1)
            self.observe(n, flags=("conflict", "pr-comments"))
        self.later(600)
        self.live(851, 2)
        self.set("o/r", "kinds", "-conflict")
        with mock.patch.object(wakes.prstate, "SETTLE_MAX_S", 600):
            for n in (850, 851):
                self.observe(n, flags=("conflict", "pr-comments"))
        self.assertTrue(self.ack(850, 1)["acked"])
        self.call_subscribe(851, sub(851, 2, push={"sha": "bbbbbbb2", "at": int(self.t)}), branch=True)
        self.assertEqual(self.state(851)["owner"], conv(851, 2))

    def test_a_resume_under_a_rule_leaves_another_wakes_delivery_alone(self):
        for k in (1, 2):
            self.call_subscribe(844, sub(844, k))
        self.observe(844, flags=("conflict",))
        with mock.patch.object(wakes.prstate, "SETTLE_MAX_S", 600):  # the conflict's wake stays the missed one
            self.observe(844, flags=("review-threads",))
        self.set("o/r", "kinds", "-conflict")
        self.live(844, 1)
        self.fx.log.clear()

        def resumed(request):  # subscriber 2 resumes while the threads' wake is on its way to subscriber 1
            self.live(844, 2)
            self.assertEqual(list(wakes.session(conv(844, 2), True, now=self.t)), [])
        self.fx.during = resumed
        self.observe(844, flags=("review-threads",))
        self.fx.during = None
        self.assertEqual(self.held(844), ["review-threads"])
        self.observe(844, flags=("review-threads",))
        self.assertEqual(self.headers(844), ["review-threads"])

    def test_a_push_of_another_head_takes_a_missed_wake_a_rule_kept_from_a_resume(self):
        self.subscribe(845, 1)
        self.observe(845, flags=("conflict",))
        self.live(845, 1, False)
        self.session(845, 1, False)
        self.assertIn("missed", self.state(845))
        self.set("o/r", "kinds", "-conflict")
        self.live(845, 1)
        self.assertEqual(self.session(845, 1, True), [])
        self.live(845, 2)
        self.call_subscribe(845, sub(845, 2, push={"sha": "bbbbbbb2", "at": int(self.t)}), branch=True)
        self.assertEqual(self.state(845)["owner"], conv(845, 2))
        self.set("o/r", "kinds")
        self.observe(845, sha="bbbbbbb2", flags=("conflict",))
        self.assertEqual([r["request"]["conv"] for r in self.deliveries(845)], [conv(845, k) for k in (1, 2)])

    def resumed_under_a_rule(self, n, after):
        """PR n's owner resumes after seconds past its wake, under a rule of 5 minutes, with no read since."""
        self.subscribe(n, 1)
        self.observe(n, flags=BOTH)
        self.later(after)
        self.set("o/r", "kinds", "-review-threads", "--for", "5m")
        self.assertEqual(self.session(n, 1, True), [])

    def test_an_owner_a_rule_kept_its_wake_from_at_a_resume_is_not_offline_for_no_ack(self):
        self.resumed_under_a_rule(838, 590)  # its ack is due at 600, the rule ends at 890
        self.later(299)
        self.assertEqual((self.statuses(838), len(self.sends(838))), ([("1", "active", None)], 1))
        self.later(1)
        for _ in range(3):
            self.observe(838, flags=BOTH)
        self.assertEqual(self.headers(838), ["conflict+review-threads"] * 2, "the wake it was shown, then again once the rule ended")
        self.assertEqual(self.held(838), list(BOTH))

    def test_an_ack_of_a_wake_a_rule_kept_from_a_resume_answers_nothing_until_it_is_sent_again(self):
        self.resumed_under_a_rule(839, 0)
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": "c839-1"}):
            self.assertEqual(self.cos("ack", URL.format(839), "done"), (
                1, "", f"cos ack: this session holds no delivered wake on {URL.format(839)}, so nothing was acked; most "
                "often a newer state of the PR replaced that wake, and a new WAKE follows if it needs this session\n"))
            self.later(300)
            for _ in range(3):
                self.observe(839, flags=BOTH)
            self.assertEqual(self.headers(839), ["conflict+review-threads"] * 2)
            self.assertEqual(self.cos("ack", URL.format(839), "done")[0], 0)
        self.observe(839, flags=BOTH)
        self.assertEqual(len(self.sends(839)), 2)

    def test_the_wake_after_a_resume_a_rule_kept_it_from_shows_its_thread_as_the_last_read_has_it(self):
        self.resumed_under_a_rule(840, 0)
        edited = {"flags": BOTH, "threads": [dict(THREAD, body="leave the name alone")]}
        self.observe(840, **edited)
        self.later(300)
        for _ in range(3):
            self.observe(840, **edited)
        self.assertEqual(self.headers(840), ["conflict+review-threads", "conflict", "conflict+review-threads"])
        self.assertIn("leave the name alone", self.sends(840)[-1])

    def test_a_rule_set_after_the_pass_chose_the_send_still_stops_it(self):
        self.subscribe(831, 1)
        asked, found = wakes.asked, []

        def raced(*args):
            jobs = asked(*args)
            found.extend(jobs)
            if len(found) == 2:  # the pass found the offer, then checked it again just before the send
                self.set("o/r", "kinds", "-review-threads")
            return jobs
        with mock.patch.object(wakes, "asked", raced):
            self.observe(831, flags=("review-threads",))
        self.assertEqual(len(found), 2)
        self.assertEqual(self.sends(831), [])

    def test_a_wake_for_the_kinds_left_counts_its_ci_round(self):
        self.set("o/r", "kinds", "-review-threads")
        self.subscribe(827, 1)
        for sha in ("aaaaaaa1", "bbbbbbb2"):
            self.observe(827, sha=sha, flags=("ci-failed", "review-threads"))
        self.assertEqual(self.headers(827), ["ci-failed"] * 2)
        self.assertEqual(self.sends(827)[1].split("\n")[1][:8], "round 2:")

    def test_a_wake_offered_before_the_rule_is_not_sent_after_it(self):
        reads = {816: ("review-threads",), 817: BOTH, 825: BOTH}
        for n, flags in reads.items():
            self.call_subscribe(n, sub(n, 1))
            self.fx.replies[conv(n, 1)] = "unknown"
            self.observe(n, flags=flags)
            self.live(n, 1)
        self.fx.replies.clear()
        for n in reads:  # offered, the send still to come
            self.put(n, lambda doc: wakes.offer(doc, doc["last"]["wake_key"], self.t, failover=True))
        for n in (816, 817):
            self.set(f"o/r#{n}", "kinds", "-review-threads")
        self.assertEqual([self.state(n)["pending"]["phase"] for n in reads], ["offered"] * 3)
        self.run_pass()
        self.assertEqual([self.headers(n) for n in reads], [[], [], ["conflict+review-threads"]])
        for n in (816, 817):
            self.observe(n, flags=reads[n])
        self.assertEqual((self.headers(816), self.headers(817)), ([], ["conflict"]))

    def test_a_rule_set_while_a_reads_logs_are_read_holds_for_that_read(self):
        self.subscribe(818, 1)

        def ruled(*args, read=wakes.logs):
            self.set("o/r#818", "kinds", "-review-threads")
            return read(*args)
        with mock.patch.object(wakes, "logs", ruled):
            self.observe(818, flags=BOTH)
        self.assertEqual((self.headers(818), self.state(818)["last"]["dropped"]), (["conflict"], ["review-threads"]))

    def test_a_wake_missed_before_the_rule_is_not_replayed_nor_popped_up_after_it(self):
        for n in (819, 820):
            self.fx.failing.add("--notify")  # the pop-up stays owed
            self.call_subscribe(n, sub(n, 1))
            self.observe(n, flags=("review-threads",))
            self.assertIn("missed", self.state(n))
        self.fx.failing.clear()
        before = [len(self.popups(n)) for n in (819, 820)]
        self.set("o/r#819", "kinds", "-review-threads")
        self.run_pass()
        self.assertEqual([len(self.popups(n)) - b for n, b in zip((819, 820), before)], [0, 1])
        self.assertEqual((self.session(819, 1, True), len(self.session(820, 1, True))), ([], 1))

    def ended(self, n, end):
        """PR n, its threads' wake delivered, then acked, then a rule that drops the kind, which end ends."""
        self.subscribe(n, 1)
        self.observe(n, flags=("review-threads",))
        self.ack(n, 1)
        self.set(f"o/r#{n}", "kinds", "-review-threads", "--for", "2h")
        self.t += 7199
        self.observe(n, flags=("review-threads",))
        self.assertEqual(len(self.sends(n)), 1, "the rule holds")
        end()
        for _ in range(3):
            self.observe(n, flags=("review-threads",))
        self.assertEqual(self.headers(n), ["review-threads"] * 2, "the wake once more, and no third")

    def test_a_removed_rule_sends_the_open_kinds_wake_once(self):
        self.ended(821, lambda: self.set("o/r#821", "kinds"))

    def test_an_expired_rule_sends_the_open_kinds_wake_once(self):
        def passes():
            self.t += 1
        self.ended(822, passes)

    def test_the_stored_read_keeps_the_flag_so_watches_shows_it_and_the_queue_does_not_list_the_pr(self):
        bin_ = self.dir / "bin"
        bin_.mkdir()
        for name, body in (("rex-agents", "echo '{\"workers\": []}'"), ("reason-network", "echo '{\"sessions\": []}'"),
                           ("rex", "exit 1"), ("gh", "exit 1"), ("ledger", "exit 1")):
            (bin_ / name).write_text(f"#!/bin/sh\n{body}\n")
            (bin_ / name).chmod(0o755)
        env = dict(os.environ, PATH=f"{bin_}:{os.environ['PATH']}", REASON_NETWORK=str(bin_ / "reason-network"))

        def run(*args):
            code = f"import sys; sys.path.insert(0, {str(ROOT)!r}); from cos import cli; sys.exit(cli.main({list(args)!r}))"
            return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env).stdout
        self.set("*", "kinds", "-review-threads")
        self.subscribe(823, 1)
        for flags, shown, queued in ((("review-threads",), ["review-threads"], 0), ((), [], 1)):
            self.run_pass({URL.format(823): pr_facts(823, flags=flags, review="APPROVED")})
            [row] = json.loads(run("watches", "--json"))["rows"]
            self.assertEqual((row["label"], row["flags_pr"]), ("o/r#823", shown))
            self.assertEqual(run("queue", "--json").count('"watch:ready:o/r#823"'), queued, flags)
        self.assertEqual(self.deliveries(823), [])

    def test_a_store_with_no_rules_sends_what_it_sends_without_the_row(self):
        self.subscribe(824, 1)
        s = self.observe(824, flags=(*BOTH, "pr-comments"))
        self.assertNotIn(rules.ROW, wakes.read())
        self.assertEqual((self.headers(824), list(self.state(824)["delivered"])),
                         (["conflict+review-threads+pr-comments"], [s["wake_key"]]))
        self.assertIs(wakes.prstate.only(s, rules.dropped({}, URL.format(824), self.t)), s)


class SettledKindsTests(Ruled, unittest.TestCase):
    ACK_S, SETTLE_MIN = "600", "5"  # so a state another read replaced waits for the read that confirms it

    def test_a_late_ack_after_a_rule_does_not_answer_a_thread_edited_since_its_session_saw_it(self):
        self.subscribe(854, 1)
        for _ in range(2):
            self.observe(854, flags=("review-threads",))
        self.live(854, 1, False)
        self.later(600)
        self.set("o/r", "kinds", "-review-threads")
        self.live(854, 1)
        self.assertEqual(self.session(854, 1, True), [])
        self.observe(854, flags=("review-threads",))
        self.set("o/r", "kinds")
        edited = {"flags": ("review-threads",), "threads": [dict(THREAD, body="leave the name alone")]}
        self.observe(854, **edited)
        self.ack(854, 1)
        for _ in range(3):
            self.observe(854, **edited)
        self.assertEqual(["leave the name alone" in r["request"]["packet"] for r in self.deliveries(854)], [False, True])


class PauseTests(Ruled, unittest.TestCase):
    """What a pass sends of a PR paused for an hour, a pass a minute, and what goes once the pause ended each way."""
    ACK_S = "600"

    def calls(self, n):
        return self.sends(n), self.deliveries(n), self.deliveries(n, close=True), self.gh_posts(n)

    def each_end(self, first):
        for n, how in ((first, "removal"), (first + 1, "expiry")):
            with self.subTest(how):
                yield n, how

    def pause(self, n):
        self.set(f"o/r#{n}", "pause", "on", "--for", "1h")
        self.until, self.before = self.t + 3600, self.calls(n)

    def through(self, n, how):
        """The pause's passes; nobody was reached since it was set. Then it is removed a minute early, or its hour is
        over."""
        while self.t < self.until - 60:
            self.later(60)
        self.assertEqual(self.calls(n), self.before)
        if how == "removal":
            self.set(f"o/r#{n}", "pause")
        else:
            self.t = self.until

    def told(self, n):
        """The session each message of PR n went to, resumes and end notices included."""
        return [r["request"]["conv"][-1] for r in self.deliveries(n)]

    def after(self, n, **kw):
        """Two reads and a pass, the first just after the pause: what it held goes once."""
        for _ in range(2):
            self.observe(n, **kw)
        self.later(60)

    def test_a_wake_found_in_a_pause_resumes_its_session_once_after_it(self):
        for n, how in self.each_end(901):
            self.call_subscribe(n, sub(n, 1))
            self.fx.resumable.add(conv(n, 1))
            self.pause(n)
            self.observe(n, flags=("conflict",))
            self.assertEqual(self.state(n)["pending"]["phase"], "offered", "recorded, and not sent")
            self.through(n, how)
            self.assertNotIn("backoff", self.state(n), "a held wake is no send that nothing read")
            self.after(n, flags=("conflict",))
            self.assertEqual([r["reply"]["result"] for r in self.deliveries(n)], ["resumed"])

    def test_an_owner_has_a_whole_ack_delay_again_after_a_pause(self):
        for n, how in self.each_end(903):
            self.subscribe(n, 1, 2)
            self.observe(n)
            self.later(590)
            self.pause(n)
            self.run_pass()
            self.through(n, how)
            self.later(500)
            self.assertEqual((self.statuses(n), self.told(n)), ([("1", "active", None), ("2", "active", None)], ["1"]))
            self.later(100)
            self.assertEqual((self.statuses(n)[0], self.told(n)), (("1", "offline", "no ack"), ["1", "2"]))

    def test_a_wake_answered_before_or_in_a_pause_does_not_come_again(self):
        for n, how in self.each_end(905):
            for pr, paused_first in ((n, False), (n + 10, True)):
                self.subscribe(pr, 1)
                self.observe(pr)
                if paused_first:
                    self.pause(pr)
                self.assertTrue(self.ack(pr, 1)["acked"])
                if not paused_first:
                    self.pause(pr)
                self.observe(pr)
                self.through(pr, how)
                self.after(pr)
                self.assertEqual(self.told(pr), ["1"])

    def test_a_session_resumed_in_a_pause_is_shown_nothing_and_gets_its_wake_after_it(self):
        for n, how in self.each_end(907):
            self.subscribe(n, 1, 2)
            self.observe(n)
            self.pause(n)
            self.assertEqual(self.session(n, 1, True), [])
            self.observe(n)
            self.through(n, how)
            self.assertEqual(self.told(n), ["1"])
            self.after(n)
            self.assertEqual((self.told(n), self.statuses(n)[0]), (["1", "1"], ("1", "active", None)))

    def test_a_wake_handed_on_in_a_pause_goes_to_the_next_session_though_one_read_showed_another_state(self):
        for n, how in self.each_end(909):
            self.subscribe(n, 1, 2)
            self.observe(n, flags=("conflict",))
            self.pause(n)
            self.live(n, 1, False)
            self.session(n, 1, False)
            self.observe(n, flags=("ci-failed",))
            self.observe(n, flags=("conflict",))
            self.through(n, how)
            self.after(n, flags=("conflict",))
            self.assertEqual([e.split(" ")[1:4] for e in self.sends(n)],
                             [[f"a{n}/s{k}", "WAKE", "conflict"] for k in (1, 2)])

    def test_a_wake_held_until_its_pause_ends_within_a_pass_is_not_lost_to_the_read_of_that_pass(self):
        self.subscribe(934, 1, 2)
        self.observe(934, flags=("conflict",))
        self.pause(934)
        self.live(934, 1, False)
        self.session(934, 1, False)
        self.t = self.until - 1

        def over(*args, pick=wakes.logs):
            self.assertEqual(self.calls(934), self.before)
            self.t = self.until
            return pick(*args)
        with mock.patch.object(wakes, "logs", over):
            self.observe(934, flags=("ci-failed",))
        self.after(934, flags=("conflict",))
        self.assertEqual([e.split(" ")[1:4] for e in self.sends(934)],
                         [[f"a934/s{k}", "WAKE", kind] for k, kind in ((1, "conflict"), (2, "ci-failed"), (2, "conflict"))])

    def test_a_wake_handed_on_while_a_read_of_another_state_is_taken_in_a_pause_goes_after_it(self):
        self.subscribe(935, 1, 2)
        self.observe(935, flags=("conflict",))
        self.pause(935)

        def ends(*args, pick=wakes.logs):
            self.live(935, 1, False)
            list(wakes.session(conv(935, 1), False, now=self.t))
            return pick(*args)
        with mock.patch.object(wakes, "logs", ends):
            self.observe(935, flags=("ci-failed",))
        self.observe(935, flags=("conflict",))
        self.through(935, "expiry")
        self.after(935, flags=("conflict",))
        self.assertEqual([e.split(" ")[1:4] for e in self.sends(935)],
                         [[f"a935/s{k}", "WAKE", "conflict"] for k in (1, 2)])

    def test_a_wake_handed_on_as_a_pause_starts_within_a_read_of_another_state_goes_after_it(self):
        self.subscribe(943, 1, 2)
        self.observe(943, flags=("conflict",))

        def ends(*args, pick=wakes.logs):
            self.pause(943)
            self.live(943, 1, False)
            list(wakes.session(conv(943, 1), False, now=self.t))
            return pick(*args)
        with mock.patch.object(wakes, "logs", ends):
            self.observe(943, flags=("ci-failed",))
        self.observe(943, flags=("conflict",))
        self.through(943, "expiry")
        self.after(943, flags=("conflict",))
        self.assertEqual([e.split(" ")[1:4] for e in self.sends(943)],
                         [[f"a943/s{k}", "WAKE", "conflict"] for k in (1, 2)])

    def test_a_wake_handed_on_goes_after_a_pause_that_came_and_went_within_one_pass(self):
        # Session 1 ends with no pass after, handing its wake to 2. The pass's first drain lists that send, a pause comes
        # just before it goes, and the CI log lookup of the read removes the pause before the read is stored.
        self.subscribe(952, 1, 2)
        for _ in range(2):
            self.observe(952, flags=("conflict",))
        self.live(952, 1, False)
        list(wakes.session(conv(952, 1), False, now=self.t))
        steps = []

        def comes(url, read=wakes.read_pr):
            if not steps:
                steps.append(self.set("o/r#952", "pause", "on"))
            return read(url)

        def goes(*args, pick=wakes.logs):
            if len(steps) == 1:
                steps.append(self.set("o/r#952", "pause"))
            return pick(*args)
        with mock.patch.object(wakes, "read_pr", comes), mock.patch.object(wakes, "logs", goes):
            self.observe(952, flags=("ci-failed",))
        sent = lambda: [e.split(" ")[1:4] for e in self.sends(952)]  # noqa: E731
        self.assertEqual((len(steps), sent()), (2, [["a952/s1", "WAKE", "conflict"], ["a952/s2", "WAKE", "ci-failed"]]))
        for _ in range(2):
            self.observe(952, flags=("conflict",))
        self.assertEqual(sent()[-1], ["a952/s2", "WAKE", "conflict"])

    def test_a_wake_or_pop_up_a_pause_kept_from_the_first_drain_goes_though_the_pause_ends_before_its_next_round(self):
        # Session 1 ends with no pass after: PR 955's wake is handed to 2, and 956's, with nobody left, is missed. A pause
        # comes just before the drain runs each, and goes before the drain's next round lists the PR again; the read
        # that follows shows ci-failed for 955 and nothing for 956.
        for n, ks in ((955, (1, 2)), (956, (1,))):
            self.subscribe(n, *ks)
            for _ in range(2):
                self.observe(n, flags=("conflict",))
            self.live(n, 1, False)
            list(wakes.session(conv(n, 1), False, now=self.t))
            steps = []

            def comes(url, read=wakes.read_pr):
                if not steps:
                    steps.append(self.set(f"o/r#{n}", "pause", "on"))
                return read(url)

            def goes(*args, pick=wakes.read, **more):
                if len(steps) == 1 and not more.get("only"):  # the next round's list, not read_pr
                    steps.append(self.set(f"o/r#{n}", "pause"))
                return pick(*args, **more)
            with mock.patch.object(wakes, "read_pr", comes), mock.patch.object(wakes, "read", goes):
                self.observe(n, flags=("ci-failed",) if n == 955 else ())
            self.assertEqual(len(steps), 2)
        self.assertEqual(([e.split(" ")[1:4] for e in self.sends(955)][-2], len(self.popups(956))),
                         (["a955/s2", "WAKE", "conflict"], 1), "the pass sent each once the pause was gone")
        self.subscribe(956, 2)
        for _ in range(2):
            for n in (955, 956):
                self.observe(n, flags=("conflict",))
        for n in (955, 956):
            self.assertIn([f"a{n}/s2", "WAKE", "conflict"], [e.split(" ")[1:4] for e in self.sends(n)])

    def test_a_wake_handed_on_goes_after_a_pause_that_held_its_send_alone(self):
        # Session 1 ends with no pass after, handing its wake to 2. The pause comes as the send reads its PR's doc, and
        # goes once the send returns, so only the send's own check sees it; in PR 959 a rule that drops the wake's kind
        # comes and goes with it.
        for n, more in ((958, ()), (959, ("kinds", "-conflict"))):
            self.subscribe(n, 1, 2)
            for _ in range(2):
                self.observe(n, flags=("conflict",))
            self.live(n, 1, False)
            list(wakes.session(conv(n, 1), False, now=self.t))
            reads, steps = [], []

            def comes(url, read=wakes.read_pr):
                reads.append(url)
                if len(reads) == 2:  # the drain's read, then the send's own
                    steps.append(self.set(f"o/r#{n}", "pause", "on"))
                    if more:
                        self.set("o/r", *more)
                return read(url)

            def sends(*args, send=wakes.offer_wake):
                got = send(*args)
                if len(steps) == 1:
                    steps.append(self.set(f"o/r#{n}", "pause"))
                    if more:
                        self.set("o/r", more[0])
                return got
            with mock.patch.object(wakes, "read_pr", comes), mock.patch.object(wakes, "offer_wake", sends):
                self.observe(n, flags=("ci-failed",))
            self.assertEqual(len(steps), 2)
            for _ in range(2):
                self.observe(n, flags=("conflict",))
            self.assertIn([f"a{n}/s2", "WAKE", "conflict"], [e.split(" ")[1:4] for e in self.sends(n)])

    def test_a_wake_handed_on_goes_after_a_pause_its_first_drain_met_between_two_clock_reads(self):
        # PR 957 exempts itself from a wider pause until just before that pause ends. The pass's first drain reads the
        # clock as the exemption runs out, and its read is stored after the wider pause ended too.
        self.subscribe(957, 1, 2)
        for _ in range(2):
            self.observe(957, flags=("conflict",))
        self.live(957, 1, False)
        list(wakes.session(conv(957, 1), False, now=self.t))
        self.set("o/r#957", "pause", "off", "--for", "1m")
        start = self.t
        self.t += 1
        self.set("*", "pause", "on", "--for", "1m")
        ticks = iter((59.9, 60.5))
        self.t = start + 59.9

        def clock():
            self.t = start + next(ticks, 62)
            return self.t

        def lookup(*args, pick=wakes.logs):
            self.t = start + 62
            return pick(*args)
        with mock.patch.object(wakes, "logs", lookup):
            wakes.apply({URL.format(957): pr_facts(957, flags=("ci-failed",))}, {}, clock, self.fx, {}, self.t)
        for _ in range(2):
            self.observe(957, flags=("conflict",))
        self.assertIn(["a957/s2", "WAKE", "conflict"], [e.split(" ")[1:4] for e in self.sends(957)])

    def test_a_wake_handed_on_as_its_pause_ends_within_a_read_goes_to_the_session_it_was_handed_to(self):
        self.subscribe(940, 1, 2, 3)
        self.observe(940, flags=("conflict",))
        self.pause(940)
        self.live(940, 1, False)
        self.session(940, 1, False)
        self.t = self.until - 1

        def ends(*args, pick=wakes.logs):
            self.live(940, 2, False)
            list(wakes.session(conv(940, 2), False, now=self.t))
            self.t = self.until
            return pick(*args)
        with mock.patch.object(wakes, "logs", ends):
            self.observe(940, flags=("ci-failed",))
        self.after(940, flags=("conflict",))
        self.assertEqual(self.sends(940)[-1].split(" ")[1:4], ["a940/s3", "WAKE", "conflict"])

    def test_a_push_after_a_resume_in_a_pause_takes_back_the_missed_wake_it_answers(self):
        for n, watches in ((941, False), (942, True)):
            self.subscribe(n, 1)
            self.observe(n, flags=("conflict",))
            self.pause(n)
            self.session(n, 1, False)
            if watches:
                self.call_subscribe(n, sub(n, 2))
            self.assertEqual(self.session(n, 1, True), [])
            wakes.subscribe(URL.format(n), sub(n, 1, push={"sha": "bbbbbbb2", "at": int(self.t)}), now=self.t, branch=True)
            doc = self.state(n)
            self.assertEqual((doc.get("pending"), doc.get("missed"), doc["owner"], doc["due"]),
                             (None, None, conv(n, 1), self.t))

    def test_a_session_back_for_a_missed_wake_in_a_pause_leaves_nobody_told_that_none_can_take_it(self):
        self.subscribe(936, 1, 2)
        self.observe(936)
        self.pause(936)
        for k in (1, 2):
            self.session(936, k, False)
        self.assertIn("missed", self.state(936))
        self.assertEqual(self.session(936, 1, True), [])
        self.through(936, "removal")
        self.run_pass()
        self.assertEqual((self.popups(936), "missed" in self.state(936)), ([], False))
        self.assertEqual(self.told(936), ["1", "1"])
        self.after(936)
        self.assertEqual(self.told(936), ["1", "1"])

    def test_a_pause_set_after_the_pass_chose_the_send_still_stops_it(self):
        self.subscribe(937, 1)

        def paused(*args, send=wakes.offer_wake):
            self.pause(937)
            send(*args)
        with mock.patch.object(wakes, "offer_wake", paused):
            self.observe(937)
        self.through(937, "expiry")
        self.after(937)
        self.assertEqual(self.told(937), ["1"])

    def test_an_end_notice_carried_over_a_week_is_not_pruned_before_it_is_told(self):
        # What the cutover writes of an end whose close it found unfinished: told, and telling again (end_report).
        self.subscribe(938, 1)
        self.pause(938)
        at = wakes.iso(self.t - wakes.PRUNE_S)
        self.put(938, lambda st: (st.pop("due"), st.update(
            last=dict(pr_facts(938, state="MERGED", flags=()), flags=[]), ended={"at": at},
            told={conv(938, 1): at}, telling={conv(938, 1): at})))
        self.fx.replies[conv(938, 1)] = "unknown"
        self.through(938, "removal")
        self.run_pass()
        self.fx.replies.clear()
        self.run_pass()
        self.assertEqual((self.told(938), len(self.deliveries(938, close=True))), (["1", "1"], 1))

    def test_an_end_told_a_week_ago_is_pruned_in_a_pause(self):
        self.subscribe(943, 1)
        self.observe(943, state="MERGED", flags=())
        self.run_pass()
        self.set("o/r#943", "pause", "on")
        self.t += wakes.PRUNE_S
        self.run_pass()
        self.assertEqual(self.state(943), {})

    def test_a_wake_missed_in_a_pause_pops_up_once_after_it(self):
        for n, how in self.each_end(911):
            self.subscribe(n, 1)
            self.observe(n)
            self.pause(n)
            self.session(n, 1, False)
            self.assertIn("missed", self.state(n))
            self.through(n, how)
            self.after(n)
            self.assertEqual([e.split(" needs ")[1].split(".")[0] for e in self.popups(n)],
                             ["ci-failed and no subscriber can take it"])

    def test_a_pr_that_ended_in_a_pause_tells_and_closes_each_session_once_after_it(self):
        for n, how in self.each_end(913):
            self.subscribe(n, 1, 2)
            self.pause(n)
            self.observe(n, state="MERGED", flags=())
            self.through(n, how)
            self.assertEqual((self.told(n), self.deliveries(n, close=True)), ([], []))
            self.after(n, state="MERGED", flags=())
            self.assertEqual((sorted(self.told(n)), len(self.deliveries(n, close=True))), (["1", "2"], 2))
            self.assertIn("ended", self.state(n))

    def test_a_pr_closed_and_reopened_in_a_pause_tells_nobody_it_ended(self):
        for n, how in self.each_end(915):
            self.subscribe(n, 1)
            self.pause(n)
            self.observe(n, state="CLOSED", flags=())
            self.observe(n, flags=())
            self.through(n, how)
            self.after(n, flags=())
            self.assertEqual(self.calls(n), ([], [], [], []))

    def test_a_close_asked_for_before_a_pause_goes_after_it_though_its_bound_passed(self):
        for n, how in self.each_end(917):
            self.subscribe(n, 1)
            self.fx.closes["close_idle", conv(n, 1)] = "busy: its pane reads working"
            self.observe(n, state="MERGED", flags=())
            self.pause(n)
            self.through(n, how)
            self.run_pass()
            self.assertEqual([next(k for k in ("close", "close_idle") if k in r["request"])
                              for r in self.deliveries(n, close=True)], ["close_idle", "close"])

    def test_a_close_left_unknown_pops_up_after_the_pause(self):
        for n, how in self.each_end(919):
            self.subscribe(n, 1)
            self.fx.closes.update({(k, conv(n, 1)): "unknown: no answer" for k in ("close", "close_idle")})
            self.fx.failing.add("--notify")
            self.observe(n, state="MERGED", flags=())
            for _ in range(3):
                self.later(600)
            self.assertIsNotNone(wakes.close_popup(self.state(n), conv(n, 1)))
            self.fx.failing.clear()
            self.fx.log.clear()
            self.pause(n)
            self.through(n, how)
            self.run_pass()
            self.run_pass()
            self.assertEqual([" was not closed here: no answer; " in e for e in self.popups(n)], [True])

    def test_a_review_request_and_a_ready_pop_up_due_in_a_pause_go_once_after_it(self):
        ready = {"flags": (), "review": "APPROVED", "rerequest": ["rev"]}
        for n, how in self.each_end(921):
            self.subscribe(n, 1)
            self.pause(n)
            self.observe(n, **ready)
            self.assertEqual(self.state(n)["ready"]["sha"], "aaaaaaa1", "cos queue reads it")
            self.through(n, how)
            self.assertEqual(self.calls(n), ([], [], [], []))
            self.after(n, **ready)
            self.assertEqual((len(self.gh_posts(n)), [" is ready to merge " in e for e in self.popups(n)]), (1, [True]))

    def test_a_pause_set_during_a_failed_review_request_holds_its_pop_up_and_asks_again_after_it(self):
        self.subscribe(923, 1)
        self.fx.gh_down, ask = True, self.fx.rerequest

        def paused(*args):
            self.pause(923)
            return ask(*args)
        self.fx.rerequest = paused
        self.observe(923, flags=(), rerequest=["rev"])
        self.assertEqual((len(self.gh_posts(923)), self.popups(923)), (1, []))
        self.before = self.calls(923)
        self.fx.gh_down, self.fx.rerequest = False, ask
        self.through(923, "expiry")
        self.after(923, flags=(), rerequest=["rev"])
        self.assertEqual((len(self.gh_posts(923)), self.popups(923)), (2, []))

    def test_a_question_and_a_rejection_their_commands_left_unsent_go_once_after_the_pause(self):
        for n, how in self.each_end(925):
            self.subscribe(n, 1)
            at = wakes.iso(self.t)
            self.put(n, lambda st: st.update(
                acks=[{"key": "k", "conv": conv(n, 1), "reason": "which one?", "ask": True, "popped": None, "at": at}],
                decisions=[{"sha": "aaaaaaa1", "verdict": "reject", "reason": "no test", "at": at, "told": None}]))
            self.pause(n)
            self.through(n, how)
            self.run_pass()
            self.run_pass()
            self.assertEqual([("asks you: which one?" in e, ": no test\n" in e) for e in self.sends(n)],
                             [(True, False), (False, True)])

    def test_what_a_human_or_a_session_asks_for_goes_at_once_in_a_pause(self):
        self.subscribe(927, 1)
        self.observe(927)
        self.pause(927)
        self.assertEqual(self.ack(927, 1, "which one?", ask=True)["popped"], True)
        got = wakes.decide(URL.format(927), "aaaaaaa1", "reject", "no test", fx=self.fx, now=self.t)
        self.assertEqual(got, {"recorded": True, "told": "a927/s1"})
        self.assertEqual([("asks you: which one?" in e, ": no test\n" in e) for e in self.sends(927)[1:]],
                         [(True, False), (False, True)])
        self.subscribe(927, 2)
        self.assertEqual([s["conv"][-1] for s in self.state(927)["subscribers"]], ["1", "2"])
        self.before = self.calls(927)
        self.through(927, "expiry")
        self.run_pass()
        self.assertEqual(len(self.sends(927)), 3, "each went once")

    def test_a_pause_set_while_a_wake_is_out_holds_the_one_it_is_handed_on_to(self):
        self.subscribe(928, 1, 2)
        self.fx.replies[conv(928, 1)] = "failed"
        self.fx.during = lambda _: self.pause(928)
        self.observe(928)
        self.fx.during = None
        self.assertEqual((self.told(928), self.state(928)["pending"]["to"]), (["1"], conv(928, 2)))
        self.before = self.calls(928)
        self.through(928, "expiry")
        self.after(928)
        self.assertEqual(self.told(928), ["1", "2"])

    def test_a_kinds_rule_set_in_a_pause_decides_what_goes_after_it(self):
        for n, how in self.each_end(929):
            self.subscribe(n, 1)
            self.observe(n, flags=BOTH)
            self.pause(n)
            self.set(f"o/r#{n}", "kinds", "-review-threads")
            self.through(n, how)
            self.after(n, flags=BOTH)
            self.assertEqual([e.split(" ")[3] for e in self.sends(n)], ["conflict+review-threads", "conflict"])

    def test_a_kinds_rule_over_in_a_pause_sends_an_answered_wake_again_only_if_a_read_saw_the_rule(self):
        for n, reads, want in ((931, 0, ["1"]), (939, 1, ["1", "1"])):
            self.subscribe(n, 1)
            self.observe(n, flags=BOTH)
            self.ack(n, 1)
            self.pause(n)
            self.set(f"o/r#{n}", "kinds", "-review-threads", "--for", "10m")
            for _ in range(reads):
                self.observe(n, flags=BOTH)
            self.through(n, "expiry")
            self.after(n, flags=BOTH)
            self.assertEqual(self.told(n), want)

    def test_off_at_a_narrower_scope_exempts_a_pr_and_cos_rules_says_which_rule_holds(self):
        self.set("*", "pause", "on")
        self.set("o/r#933", "pause", "off")
        for n in (932, 933):
            self.subscribe(n, 1)
            self.observe(n)
        self.assertEqual((self.told(932), self.told(933)), ([], ["1"]))
        self.assertEqual([self.listed(URL.format(n))[2].split("; ")[0] for n in (932, 933)],
                         ["pause: on (from *", "pause: off (from o/r#933"])
        self.set("*", "pause")
        self.assertEqual(self.listed(URL.format(932))[2], "pause: no rule")


class HistoryTests(unittest.TestCase):
    # Steps of tests/rules_histories.py, each history with the promise it broke once.
    BROKE = {
        "once: a missed wake of two kinds, one read under a rule, then the rule's end": [
            ("flags", "conflict+pr-comments"), ("read",), ("read",), ("rule", "o/r", "conflict", None), ("read",),
            ("watch", 1), ("rule", "o/r", "", None), ("settle",)],
        "offline: a resume under a rule": [
            ("watch", 1), ("flags", "review-threads+pr-comments"), ("settle",), ("rule", "o/r", "review-threads", 90),
            ("resume", 1), ("wait", 601)],
        "text: a thread edited after that resume": [
            ("watch", 1), ("flags", "review-threads"), ("settle",), ("rule", "o/r", "review-threads", 30), ("resume", 1),
            ("text", "two"), ("settle",)],
        "acked: an ack after that resume": [
            ("watch", 1), ("flags", "conflict"), ("settle",), ("rule", "o/r", "conflict", 30), ("resume", 1),
            ("rule", "o/r", "", None), ("ack", 1), ("settle",)],
        "told: another state for one read after that resume": [
            ("watch", 1), ("flags", "conflict"), ("settle",), ("rule", "o/r", "conflict", None), ("resume", 1),
            ("rule", "o/r", "", None), ("flags", "conflict+review-threads"), ("read",), ("flags", "conflict"), ("settle",)],
        "told: a wake handed on as a rule ends, and another state for one read": [
            ("watch", 1), ("watch", 2), ("rule", "o/r", "pr-comments", None), ("flags", "conflict+pr-comments"),
            ("settle",), ("rule", "o/r", "", None), ("end", 1), ("flags", "conflict+review-threads"), ("read",),
            ("flags", "conflict"), ("settle",)],
        "acked: that resume, with the PR back in a state that was answered": [
            ("watch", 1), ("flags", "review-threads"), ("settle",), ("ack", 1), ("flags", "review-threads+pr-comments"),
            ("settle",), ("flags", "review-threads"), ("read",), ("rule", "o/r", "pr-comments", None), ("resume", 1),
            ("rule", "o/r", "", None), ("settle",)],
        "text: a wake that waited, its thread edited as the dropped kind closed": [
            ("flags", "conflict+review-threads"), ("rule", "o/r", "conflict", None), ("settle",),
            ("rule", "o/r", "", None), ("watch", 2), ("text", "two"), ("flags", "review-threads"), ("settle",)],
        "text: a held wake, its thread edited as the dropped kind closed, then its ack timer": [
            ("watch", 1), ("watch", 2), ("flags", "conflict+review-threads"), ("rule", "o/r", "conflict", None),
            ("read",), ("read",), ("rule", "o/r", "", None), ("wait", 601), ("text", "two"), ("flags", "review-threads"),
            ("read",)],
        "once: a held wake, as a rule starts on a kind that had closed and comes back": [
            ("flags", "ci-failed+pr-comments"), ("settle",), ("watch", 2), ("flags", "ci-failed"),
            ("rule", "o/r", "pr-comments", 90), ("settle",), ("flags", "ci-failed+pr-comments"), ("read",), ("read",)],
        "text: a missed wake, its thread edited as the dropped kind closed, then a resume": [
            ("watch", 1), ("flags", "conflict+review-threads"), ("rule", "o/r", "conflict", None), ("read",), ("read",),
            ("wait", 601), ("rule", "o/r", "", None), ("text", "two"), ("flags", "review-threads"), ("read",),
            ("resume", 1)],
        "text: a held wake a rule makes new": [
            ("watch", 1), ("flags", "conflict+review-threads"), ("read",), ("read",), ("flags", "review-threads"),
            ("read",), ("read",), ("flags", "conflict+review-threads"), ("read",), ("rule", "o/r", "conflict", None),
            ("text", "two"), ("read",)],
        "acked: an ack under the rule, after that resume": [
            ("watch", 1), ("flags", "conflict"), ("read",), ("rule", "o/r", "conflict", None), ("resume", 1), ("ack", 1),
            ("rule", "o/r", "", None), ("settle",)],
        "once: a resume while the wake that replaced a missed one is on its way to another session": [
            ("watch", 1), ("rule", "o/r", "review-threads", None), ("flags", "conflict+review-threads"), ("read",),
            ("read",), ("end", 1), ("rule", "o/r", "", None), ("watch", 2), ("read",), ("meanwhile", "resume", 1),
            ("read",), ("ack", 2), ("read",), ("read",)],
        "text: a wake handed on under a change, its thread edited, and another state for one read": [
            ("watch", 1), ("watch", 2), ("rule", "o/r", "conflict", None), ("flags", "conflict+review-threads"),
            ("read",), ("read",), ("rule", "o/r", "", None), ("end", 1), ("text", "two"), ("read",),
            ("flags", "review-threads"), ("read",), ("read",)],
        "late: an ack of a missed wake after another session watched under a rule": [
            ("watch", 1), ("flags", "review-threads+pr-comments"), ("read",), ("read",), ("wait", 601),
            ("rule", "o/r", "pr-comments", None), ("watch", 2), ("read",), ("ack", 1), ("rule", "o/r", "", None),
            ("settle",)],
        "popup: a missed wake that a newer state replaced, with a live session subscribed": [
            ("watch", 1), ("rule", "o/r", "review-threads", None), ("flags", "conflict+review-threads"), ("read",),
            ("read",), ("rule", "o/r", "", None), ("end", 1), ("watch", 2), ("read",)],
        "early: a retry, and a state already answered for one read": [
            ("watch", 1), ("watch", 2), ("flags", "review-threads"), ("read",), ("read",), ("ack", 1),
            ("rule", "o/r", "pr-comments", None), ("thread", "T2"), ("flags", "review-threads+pr-comments"), ("read",),
            ("read",), ("unread", 2), ("wait", 601), ("rule", "o/r", "", None), ("flags", "review-threads"),
            ("thread", "T1"), ("read",), ("thread", "T2"), ("read",)],
        "acked: a late ack of a missed wake that two other states replaced, and the PR back in its state": [
            ("flags", "ci-failed+review-threads"), ("read",), ("read",), ("watch", 3), ("wait", 601),
            ("blip", "ci-failed"), ("resume", 3), ("blip", "review-threads"), ("ack", 3), ("settle",)],
        "late: an ack of a missed wake, as the PR shows a state its sessions got before it": [
            ("watch", 3), ("watch", 1), ("flags", "conflict+ci-failed"), ("die", 3), ("read",), ("read",),
            ("blip", "conflict"), ("read",), ("end", 1), ("read",), ("end", 3), ("ack", 1)],
        "once: two sessions resume during one send, and the one it was for resumes again": [
            ("watch", 1), ("watch", 2), ("flags", "ci-failed+changes-requested"), ("settle",),
            ("meanwhile", "resume", 1), ("blip", "changes-requested"), ("blip", "changes-requested"), ("settle",),
            ("settle",), ("settle",), ("blip", "changes-requested"), ("read",), ("meanwhile", "resume", 1),
            ("meanwhile", "resume", 2), ("resume", 2), ("flags", "changes-requested")],
        "back: two resumes during one send, and the thread edited": [
            ("flags", "changes-requested+review-threads"), ("settle",), ("text", "two"), ("read",),
            ("meanwhile", "resume", 1), ("meanwhile", "resume", 1), ("watch", 1)],
        "unseen: a late ack after a resume and two reads under a rule": [
            ("flags", "review-threads+pr-comments"), ("join", 2), ("settle",), ("wait", 601),
            ("rule", "o/r#1", "review-threads+pr-comments", 90), ("resume", 2), ("read",), ("read",), ("ack", 2)],
        "unseen: a late ack after a resume under a rule on one of two kinds, and one read": [
            ("flags", "review-threads+pr-comments"), ("join", 2), ("settle",), ("wait", 601),
            ("rule", "o/r", "pr-comments", None), ("resume", 2), ("read",), ("rule", "o/r", "", None), ("text", "two"),
            ("read",), ("ack", 2)],
        "unseen: a late ack after a resume under a rule no read saw, and the thread edited": [
            ("watch", 1), ("flags", "review-threads"), ("settle",), ("wait", 601), ("rule", "o/r", "review-threads", None),
            ("resume", 1), ("rule", "o/r", "", None), ("blip", "ci-failed+review-threads"), ("text", "two"), ("read",),
            ("ack", 1), ("settle",)],
        "late: an ack after another session was shown nothing at its resume": [
            ("watch", 3), ("join", 1), ("flags", "pr-comments"), ("settle",), ("end", 3),
            ("flags", "changes-requested+pr-comments"), ("end", 1), ("read",), ("resume", 3), ("ack", 1)],
        "reached: a wake held through a rule, an end and a read that shows nothing": [
            ("watch", 3), ("flags", "review-threads+pr-comments"), ("push", 1, False), ("settle",),
            ("flags", "review-threads"), ("wait", 601), ("settle",),
            ("rule", "*", "review-threads+pr-comments", 90), ("end", 1), ("blip", ""), ("read",)],
        "paused: the chief's ring": [
            ("join", 1), ("flags", "conflict"), ("pause", "*", "on", None), ("die", 1), ("read",), ("read",), ("chief",)],
        "offline: an ack delay that ran out in a pause": [
            ("watch", 1), ("flags", "conflict"), ("settle",), ("pause", "o/r#1", "on", 400), ("wait", 601)],
        "reached: a wake handed on in a pause, and another state for one read": [
            ("watch", 2), ("watch", 3), ("flags", "changes-requested"), ("settle",), ("pause", "*", "on", None), ("end", 2),
            ("blip", "conflict"), ("read",)],
        "told: a session that ends and a pause that runs out, both during one read of another state": [
            ("watch", 1), ("watch", 3), ("flags", "conflict"), ("read",), ("lookup", 1, 400), ("pause", "*", "on", 400),
            ("blip", ""), ("settle",)],
        "reached: the last session in line ends in a pause during a read that shows nothing": [
            ("flags", "changes-requested+review-threads"), ("watch", 2), ("end", 2), ("meanwhile", "watch", 1), ("read",),
            ("join", 3), ("read",), ("settle",), ("pause", "o/r#1", "on", None), ("end", 3), ("lookup", 1, 400),
            ("blip", "")],
        "late: an ack of a wake missed in a pause, after a read of fewer kinds": [
            ("flags", "conflict+changes-requested"), ("read",), ("read",), ("watch", 3), ("pause", "*", "on", 400),
            ("end", 3), ("blip", "changes-requested"), ("ack", 3)],
        "reached: a wake handed on in a pause, then a read of nothing, on a head whose other wake popped up": [
            ("watch", 1), ("flags", "ci-failed"), ("read",), ("read",), ("end", 1), ("resume", 1), ("watch", 2),
            ("flags", "conflict"), ("read",), ("pause", "*", "on", None), ("end", 1), ("lookup", 2, 0), ("blip", ""),
            ("watch", 3)],
        "alarm: the pop-up, with the missed wake on offer to a session that joined in a pause": [
            ("flags", "review-threads"), ("pausing", 90), ("chief",), ("read",), ("read",), ("read",), ("join", 3)],
        "alarm: the chief's item, with the missed wake on offer to a session that joined": [
            ("flags", "changes-requested"), ("chief",), ("lookup", 1, 0), ("settle",), ("join", 3), ("chief",)]}

    def test_no_history_that_once_broke_a_promise_breaks_one(self):
        for name, history in self.BROKE.items():
            with self.subTest(name):
                self.assertIsNone(histories.play(history)[0])

    def test_no_random_history_of_rules_breaks_a_promise(self):
        for seed in range(150):
            history = histories.drawn(seed, "rules")
            self.assertIsNone(histories.play(history)[0], f"seed {seed}: {history}")
