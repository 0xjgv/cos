"""`cos revive --auto` (cos/bin/revive.py), which `cos serve` runs each minute: whom it resumes, when, and when it
stops and pops up the human. Rex, rex-agents, Reason, the ledger and the clock are patched; nothing real runs."""
import io
import json
import os
import shlex
import shutil
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cos" / "bin"))
import actions  # noqa: E402
import asker  # noqa: E402
import claim  # noqa: E402
import deliver  # noqa: E402
import effects  # noqa: E402
import leadpane  # noqa: E402
import restart  # noqa: E402
import revive  # noqa: E402
from test_side import FAKE_REX, stub  # noqa: E402  (the stateful fake Rex: a split adds its labelled pane)

LIVE_WORKERS, TRACKED = effects.live_workers, revive.tracked  # the real ones, which World patches

CHIEF = "claude-code:c0c0c0c0-2222-4333-8444-555555555555"
LEAD = "claude-code:1ead1ead-2222-4333-8444-555555555555"
PR = "https://github.com/o/r/pull/7"
MIN = 60


def lead_task(**kw):
    t = {"id": "a", "lead": "a", "state": "active", "updated": "2026-11-30T10:00:00Z",
         "fields": {"owner": CHIEF, "lead_conversation": LEAD, "parent_pane": "block:chief"}}
    t["fields"].update(kw.pop("fields", {}))
    return {**t, **kw}


class World(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.ledger = self.tmp / "cos-x"
        self.ledger.mkdir()
        (self.ledger / "events.jsonl").write_text("")
        env = mock.patch.dict(os.environ, {"COS_STATE": str(self.tmp)})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("LEDGER_DIR", None)
        self.t = 1_000_000.0
        self.board = {"tasks": [lead_task()]}
        self.address = None
        self.untracked, self.prs, self.popup_ok = set(), {}, True
        self.running = set()
        self.reopened, self.texts, self.configs, self.popups = [], [], [], []
        # The machine booted long before each session last wrote its transcript (now, unless written says).
        self.boot, self.written = 100.0, {}
        # The ledger's asker runs: ps reads the start time its record holds. Asker sets it down.
        self.asker_ps = "Mon Nov 30 09:00:00 2026"
        (self.ledger / "asker.json").write_text(json.dumps({"procs": [{"pid": 777, "start": self.asker_ps}]}))
        patches = [
            mock.patch.object(asker, "lstart", lambda pid, timeout=None: self.asker_ps),
            mock.patch.object(effects, "live_workers", lambda env=None, timeout=None: []),
            mock.patch.object(effects, "read_board", lambda env=None: self.board),
            mock.patch.object(effects, "conversation_address", lambda conv, timeout=60: self.address),
            mock.patch.object(effects, "lead_pr", lambda t, timeout=30: self.prs.get(t["id"], (None, "NONE"))),
            mock.patch.object(revive, "now", lambda: self.t),
            mock.patch.object(revive, "reopen", lambda ledger, t, pane, text, say, config=None: (
                self.reopened.append(t["id"]), self.texts.append(text), self.configs.append(config))),
            mock.patch.object(revive, "popup", lambda text: (self.popups.append(text), self.popup_ok)[1]),
            mock.patch.object(revive, "tracked", lambda conv: None if conv in self.untracked
                              else self.written.get(conv, self.t)),
            mock.patch.object(revive, "booted", lambda: self.boot),
            mock.patch.object(effects, "running", lambda native: any(native in c for c in self.running)),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def tick(self, minutes=0):
        self.t += minutes * MIN
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(revive.main(["--auto"]), 0)
        return out.getvalue()

    def end(self, conv):
        claim.end_mark(conv).parent.mkdir(parents=True, exist_ok=True)
        claim.end_mark(conv).write_text("prompt_input_exit")


class Auto(World):
    def test_a_no_pr_lead_that_died_uncleanly_is_resumed_after_the_grace_period(self):
        self.tick()
        self.tick(2)
        self.assertEqual(self.reopened, [])
        self.tick(1)
        self.assertEqual(self.reopened, ["a"])

    def test_a_lead_that_exited_cleanly_is_never_resumed_and_its_next_start_clears_that(self):
        self.end(LEAD)
        for _ in range(5):
            self.tick(5)
        self.assertEqual(self.reopened, [])
        claim.end_mark(LEAD).unlink()
        self.tick()
        self.tick(3)
        self.assertEqual(self.reopened, ["a"])

    def test_a_lead_with_an_open_pr_in_review_or_blocked_is_resumed_and_a_closed_task_is_not(self):
        self.prs = {"a": (PR, "OPEN")}
        for state, want in (("active", ["a"]), ("review", ["a"]), ("blocked", ["a"]), ("done", []), ("dropped", []),
                            ("todo", [])):
            self.reopened = []
            self.board = {"tasks": [lead_task(state=state, fields={"pr": PR})]}
            revive.forget(LEAD)
            self.tick(60)
            self.tick(3)
            self.assertEqual(self.reopened, want, state)

    def test_a_lead_whose_pr_merged_closed_or_cannot_be_read_is_not_resumed_and_spends_no_try(self):
        for got in ((PR, "MERGED"), (PR, "CLOSED"), (None, None)):
            self.prs = {"a": got}
            for _ in range(10):
                self.tick(1)
        self.assertEqual(self.reopened, [])
        self.prs = {}
        self.tick(1)
        self.assertEqual(self.reopened, ["a"])
        self.tick(1)
        self.assertEqual(self.reopened, ["a", "a"], "the first try came only now, so the retry waits one minute")

    def test_a_lead_whose_task_changed_hands_during_the_pass_is_not_resumed(self):
        # The pass read the task led by a; by the resume, the chief took it over (lead cleared), gave it to b, or
        # another chief took it (owner changed, lead kept). The ledger drops the lead's conversation as either changes.
        for lead, owner in ((None, CHIEF), ("b", CHIEF), ("a", "claude-code:other-chief")):
            with self.subTest(lead=lead, owner=owner):
                def taken(conv):
                    self.board = {"tasks": [lead_task(lead=lead, fields={"lead_conversation": "", "owner": owner})]}
                    return self.t
                with mock.patch.object(revive, "tracked", taken):
                    for minutes in (60, 3):
                        self.board = {"tasks": [lead_task()]}
                        self.tick(minutes)
                self.assertEqual(self.reopened, [])

    def test_a_lead_live_elsewhere_or_unread_on_reason_is_not_resumed(self):
        for address in ("lp/s-1", effects.READ_FAILED):
            self.address = address
            self.tick()
            self.tick(20)
        self.assertEqual(self.reopened, [])

    def test_a_session_that_dies_on_every_resume_gets_3_in_an_hour_then_one_pop_up(self):
        self.tick()
        times = []
        for _ in range(60):
            before = len(self.reopened)
            self.tick(1)
            if len(self.reopened) > before:
                times.append(self.t)
        self.assertEqual(len(self.reopened), 3)
        self.assertEqual([round((b - a) / MIN) for a, b in zip(times, times[1:])], [1, 5])
        self.assertEqual(len(self.popups), 1)
        self.assertIn("cos-x/a", self.popups[0])
        self.assertEqual(round((self.t - times[-1]) / MIN) >= 15, True)
        for _ in range(120):
            self.tick(1)
        self.assertEqual((len(self.reopened), len(self.popups)), (3, 1), "stopped until someone acts")
        # Someone started it: seen live, then dead again, it starts over.
        with mock.patch.object(effects, "live_workers", lambda env=None, timeout=None: [{"name": "a", "owner": "x"}]), \
                mock.patch.object(effects, "look", lambda t, live: ("live", None)):
            self.tick(1)
        self.tick(1)
        self.tick(3)
        self.assertEqual(len(self.reopened), 4)

    def test_a_hand_run_cos_revive_lifts_the_stop(self):
        self.tick()
        for _ in range(40):
            self.tick(1)
        self.assertEqual((len(self.reopened), len(self.popups)), (3, 1))
        revive.forget(LEAD)
        self.tick()
        self.tick(3)
        self.assertEqual(len(self.reopened), 4)

    def test_a_failed_read_keeps_the_backoff_and_the_stop(self):
        self.tick()
        for _ in range(40):
            self.tick(1)
        self.assertEqual((len(self.reopened), len(self.popups)), (3, 1))
        with mock.patch.object(effects, "look", lambda t, live: ("failed", "its pane cannot be read")):
            self.tick(1)
        with mock.patch.object(effects, "conversation_address", lambda conv, timeout=60: effects.READ_FAILED):
            self.tick(1)
        for _ in range(30):
            self.tick(1)
        self.assertEqual((len(self.reopened), len(self.popups)), (3, 1))

    def test_a_ledger_that_fails_keeps_the_tries_another_made(self):
        other = self.tmp / "cos-y"
        other.mkdir()
        (other / "events.jsonl").write_text("")
        boards = {"cos-x": self.board, "cos-y": {"tasks": [lead_task(id="b", lead="b",
                                                                     fields={"lead_conversation": "claude-code:b"})]}}
        look = effects.look

        def boom(t, live):
            if t["id"] == "b":
                raise RuntimeError("boom")
            return look(t, live)
        with mock.patch.object(effects, "read_board", lambda env=None: boards[Path(env["LEDGER_DIR"]).name]), \
                mock.patch.object(effects, "look", boom):
            self.tick()
            self.tick(3)
            self.assertEqual(self.reopened, ["a"])
            out = self.tick(1)
        self.assertEqual(self.reopened, ["a", "a"], "the second resume waited its minute: the first was kept")
        self.assertIn("cos-y: cos revive --auto failed: RuntimeError: boom", out)

    def test_every_death_waits_the_grace_period_even_after_a_resume(self):
        self.tick()
        self.tick(3)
        self.assertEqual(self.reopened, ["a"])
        with mock.patch.object(effects, "look", lambda t, live: ("live", None)):
            self.tick(20)
        for _ in range(3):
            self.tick(1)
        self.assertEqual(self.reopened, ["a"])
        self.tick(1)
        self.assertEqual(self.reopened, ["a", "a"])


    def test_an_untracked_session_is_never_resumed(self):
        self.untracked = {LEAD}
        for _ in range(10):
            self.tick(1)
        self.assertEqual(self.reopened, [])

    def test_an_untracked_dead_lead_costs_no_reason_or_ps_read_and_a_stopped_one_is_still_looked_at(self):
        self.untracked, asked = {LEAD}, []
        with mock.patch.object(effects, "conversation_address", lambda conv, timeout=60: asked.append(conv)), \
                mock.patch.object(effects, "running", lambda native: asked.append(native)):
            for _ in range(5):
                self.tick(1)
        self.assertEqual((asked, self.reopened), ([], []))
        # Stopped while tracked, then untracked: seen live elsewhere on Reason, it starts over.
        self.untracked = set()
        self.tick()
        for _ in range(40):
            self.tick(1)
        self.assertEqual((len(self.reopened), len(self.popups)), (3, 1))
        self.untracked, self.address = {LEAD}, "lp/s-1"
        self.tick(1)
        self.untracked, self.address = set(), None
        self.tick(1)
        self.tick(3)
        self.assertEqual(len(self.reopened), 4)

    def test_a_session_whose_process_runs_is_live_however_rex_and_reason_read(self):
        self.running = {LEAD}
        for _ in range(10):
            self.tick(1)
        self.assertEqual(self.reopened, [])

    def test_an_unread_process_table_keeps_the_stop(self):
        self.tick()
        for _ in range(40):
            self.tick(1)
        self.assertEqual((len(self.reopened), len(self.popups)), (3, 1))
        with mock.patch.object(effects, "running", lambda native: None):
            self.tick(1)
        for _ in range(30):
            self.tick(1)
        self.assertEqual((len(self.reopened), len(self.popups)), (3, 1))

    def test_a_pr_that_merges_after_the_third_resume_stops_nothing_and_pops_up_nobody(self):
        self.tick()
        for _ in range(10):
            self.tick(1)
        self.assertEqual((len(self.reopened), len(self.popups)), (3, 0))
        self.prs = {"a": (PR, "MERGED")}
        for _ in range(30):
            self.tick(1)
        self.assertEqual(self.popups, [])

    def test_a_lead_whose_records_disagree_or_whose_conversation_is_malformed_is_skipped_alone(self):
        b = lead_task(id="b", lead="b", fields={"lead_conversation": "claude-code:b"})
        for bad in ("not-a-conversation", "claude-code:other"):
            self.reopened = []
            self.board = {"tasks": [lead_task(fields={"lead_conversation": bad}), b]}
            with mock.patch.object(effects, "worker_conversation",
                                   lambda owner, name: LEAD if name == "a" else None):
                self.tick(10)
                self.tick(3)
            self.assertEqual(self.reopened, ["b"], bad)

    def test_a_task_dropped_during_a_pass_is_not_resumed(self):
        boards = [{"tasks": [lead_task()]}, {"tasks": [lead_task(state="dropped")]}]
        with mock.patch.object(effects, "read_board", lambda env=None: boards[0] if len(boards) > 1 else boards[0]):
            self.tick()
        with mock.patch.object(effects, "read_board", side_effect=[boards[0], boards[1]]):
            self.tick(3)
        self.assertEqual(self.reopened, [])

    def test_a_pending_pop_up_is_not_sent_once_its_pr_merged(self):
        self.popup_ok = False
        self.tick()
        for _ in range(30):
            self.tick(1)
        sent = len(self.popups)
        self.prs = {"a": (PR, "MERGED")}
        for _ in range(10):
            self.tick(1)
        self.assertEqual(len(self.popups), sent)

    def test_a_failed_pop_up_keeps_the_stop_and_is_sent_again(self):
        self.popup_ok = False
        self.tick()
        for _ in range(120):
            self.tick(1)
        self.assertEqual(len(self.reopened), 3, "no resume past the cap while the pop-up fails")
        self.assertGreater(len(self.popups), 50)
        self.popup_ok, sent = True, len(self.popups)
        for _ in range(10):
            self.tick(1)
        self.assertEqual((len(self.reopened), len(self.popups)), (3, sent + 1))

    def test_a_try_is_on_disk_before_its_resume_runs(self):
        seen = []
        path = self.tmp / ".sessions" / "revives.json"
        with mock.patch.object(revive, "reopen", lambda ledger, t, pane, text, say: seen.append(
                json.loads(path.read_text())[LEAD]["tries"])):
            self.tick()
            self.tick(3)
        self.assertEqual(seen, [[self.t]])

    def test_a_slow_rex_agents_is_waited_for_up_to_its_limit_and_its_failure_says_why(self):
        # Under load, rex-agents status --all took longer than cos waited: each pass saw nothing and resumed nobody.
        stub = self.tmp / "bin" / "rex-agents"
        stub.parent.mkdir()
        stub.write_text("#!/bin/sh\nsleep 1.5\necho '{\"workers\": []}'\n")
        stub.chmod(0o755)
        on_path = {"PATH": f"{stub.parent}:{os.environ['PATH']}"}
        with mock.patch.dict(os.environ, on_path), mock.patch.object(effects, "live_workers", LIVE_WORKERS), \
                mock.patch.object(effects, "SUPERVISOR_S", 1), mock.patch("sys.stderr", io.StringIO()) as err:
            for _ in range(5):
                self.assertEqual(revive.main(["--auto"]), 1)
                self.t += MIN
        self.assertEqual(self.reopened, [])
        self.assertIn("cos: rex-agents status --all timed out after 1 s\n"
                      "cos revive --auto: rex-agents status --all failed\n", err.getvalue())
        with mock.patch.dict(os.environ, on_path), mock.patch.object(effects, "live_workers", LIVE_WORKERS), \
                mock.patch.object(effects, "SUPERVISOR_S", 5):
            self.tick()
            self.tick(3)
        self.assertEqual(self.reopened, ["a"])

    def test_a_lead_that_died_with_the_machine_is_resumed_at_once_and_told_so(self):
        self.boot = self.t - 30
        self.written = {LEAD: self.boot - 600}
        self.tick()
        self.assertEqual(self.reopened, ["a"])
        for words in ("machine restarted", "died with it", "worktree", 'cos pr "$LEDGER_AS"',
                      'ledger show "$LEDGER_AS"'):
            self.assertIn(words, self.texts[0])
        # Back since the boot, it died again: that death waits the grace period and says nothing of a restart.
        with mock.patch.object(effects, "look", lambda t, live: ("live", None)):
            self.tick(1)
        self.written = {}
        self.tick(1)
        self.tick(2)
        self.assertEqual(self.reopened, ["a"])
        self.tick(1)
        self.assertEqual(self.reopened, ["a", "a"])
        self.assertNotIn("restarted", self.texts[1])

    def test_a_hand_run_cos_revive_tells_a_lead_that_last_ran_before_the_boot_the_machine_restarted(self):
        self.boot = self.t - 30
        for last in (self.boot - 600, self.t):
            with mock.patch.object(revive, "written", lambda conv, last=last: (None, last)), \
                    mock.patch.dict(os.environ, {"LEDGER_DIR": str(self.ledger)}), redirect_stdout(io.StringIO()):
                self.assertEqual(revive.main([]), 0)
        self.assertEqual(self.reopened, ["a", "a"])
        self.assertIn("machine restarted", self.texts[0])
        self.assertEqual(self.texts[1], revive.TEXT, "one that ran since the boot gets the usual text")

    def test_a_record_from_before_the_boot_neither_skips_the_grace_period_nor_holds_back_a_resume(self):
        path = self.tmp / ".sessions" / "revives.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        self.boot = self.t - 30
        pre = self.boot - 60
        # Stopped after three resumes in the hour before the boot, it died with the machine: it comes back at once.
        path.write_text(json.dumps({LEAD: {"ledger": str(self.ledger), "dead": pre - 900, "stopped": pre,
                                           "popped": pre, "tries": [pre - 900, pre - 840, pre - 540]}}))
        self.written = {LEAD: pre}
        self.tick()
        self.assertEqual((self.reopened, self.popups), (["a"], []))
        self.assertEqual(json.loads(path.read_text())[LEAD]["tries"], [self.t], "tries count from the boot")
        # Seen dead before the boot, it ran after it, then died: that death waits the grace period.
        path.write_text(json.dumps({LEAD: {"ledger": str(self.ledger), "dead": pre, "tries": []}}))
        self.written = {}
        self.tick(1)
        self.tick(2)
        self.assertEqual(self.reopened, ["a"])
        self.tick(1)
        self.assertEqual(self.reopened, ["a", "a"])


class Held(World):
    """A lead cos failover closed on its account-copy dialog on the human's wait: its task's held_until, its reset."""

    def setUp(self):
        super().setUp()
        self.reset, self.ran = self.t + 30 * MIN, []
        self.board = {"tasks": [lead_task(fields={"held_until": str(int(self.reset)), "account": "/cfg-src"})]}
        self.unhold = ["ledger", "set", "a", "--as", "revive", "--if", "lead=a", "--if", f"owner={CHIEF}", "--if",
                       "account=/cfg-src", "--if", f"held_until={int(self.reset)}", "held_until="]
        p = mock.patch.object(effects, "run", self.ledger_set)
        p.start()
        self.addCleanup(p.stop)

    def ledger_set(self, *a, env=None, timeout=None):
        """ledger set as the ledger applies it to the task: each --if KEY=VALUE must hold, or nothing is set."""
        self.ran.append(list(a))
        t, words = self.board["tasks"][0], list(a[3:])
        fields = t["fields"]
        conds = [words[i + 1].split("=", 1) for i, w in enumerate(words) if w == "--if"]
        if any(((t if k == "lead" else fields).get(k) or "") != v for k, v in conds):
            return False, "", "condition_failed"
        fields.update(w.split("=", 1) for i, w in enumerate(words) if "=" in w and words[i - 1] not in ("--if", "--as"))
        return True, "", ""

    def test_it_waits_for_its_reset_then_resumes_at_once_on_its_tasks_account_clean_exit_or_not_and_unholds(self):
        self.end(LEAD)  # Esc on its copy dialog may end it cleanly
        for _ in range(29):
            self.tick(1)
        self.assertEqual((self.reopened, self.ran), ([], []))
        self.tick(1)
        self.assertEqual((self.reopened, self.configs, self.texts), (["a"], ["/cfg-src"], [revive.HELD_TEXT]))
        self.assertEqual(self.ran, [self.unhold])

    def test_one_resumed_by_hand_since_is_not_resumed_at_its_reset_and_is_unheld(self):
        self.running = {f"claude --resume {LEAD.split(':', 1)[1]}"}  # here, outside its pane, with Reason offline
        self.tick(30)
        self.assertEqual((self.reopened, self.ran), ([], [self.unhold]))

    def test_one_whose_process_ps_cannot_read_at_its_reset_waits(self):
        with mock.patch.object(effects, "running", lambda native: None):
            self.tick(30)
        self.assertEqual((self.reopened, self.ran), ([], []))

    def test_a_hold_extended_since_its_pass_read_it_is_neither_resumed_nor_cleared(self):
        later = lead_task(fields={"held_until": str(int(self.reset + 60 * MIN)), "account": "/cfg-other"})
        reads = []
        with mock.patch.object(effects, "read_board", lambda env=None: (reads.append(env), self.board if len(reads) == 1
                                                                        else {"tasks": [later]})[1]):
            self.tick(30)
        self.assertEqual((self.reopened, self.ran), ([], []))

    def test_a_hold_extended_while_it_resumes_outlives_the_clear(self):
        extended = str(int(self.reset + 60 * MIN))

        def reopen(ledger, t, pane, text, say, config=None):
            self.board["tasks"][0]["fields"]["held_until"] = extended  # failover held it again meanwhile
            return True
        with mock.patch.object(revive, "reopen", reopen), \
                mock.patch.object(effects, "read_board", lambda env=None: json.loads(json.dumps(self.board))):
            self.tick(30)
        self.assertEqual((self.ran, self.board["tasks"][0]["fields"]["held_until"]), ([self.unhold], extended))

    def test_a_hold_failover_set_for_another_lead_while_it_resumes_outlives_the_clear(self):
        def reopen(ledger, t, pane, text, say, config=None):
            task = self.board["tasks"][0]  # given to another lead meanwhile, which failover held at the same reset
            task["lead"] = "b"
            task["fields"].update(owner="claude-code:other-chief", account="/cfg-b")
            return True
        with mock.patch.object(revive, "reopen", reopen), \
                mock.patch.object(effects, "read_board", lambda env=None: json.loads(json.dumps(self.board))):
            self.tick(30)
        self.assertEqual(self.board["tasks"][0]["fields"]["held_until"], str(int(self.reset)))

    def test_one_held_on_the_default_account_resumes_with_an_empty_config(self):
        self.board["tasks"][0]["fields"]["account"] = "default"
        self.tick(30)
        self.assertEqual(self.configs, [""])

    def test_one_seen_live_has_its_hold_cleared_and_is_not_resumed(self):
        with mock.patch.object(effects, "look", lambda t, live: ("live", None)):
            self.tick(1)
        self.assertEqual((self.reopened, self.ran), ([], [self.unhold]))


class Lost(World):
    """A lead killed before Claude Code wrote its transcript: its rex-agents record names its conversation and when it
    launched, after this --auto first ran, and no config home holds a transcript of it. tracked() runs for real, on a
    home with the SessionEnd hook; cos start --recover (recover) is patched."""

    def setUp(self):
        super().setUp()
        env = mock.patch.dict(os.environ, {"HOME": str(self.tmp / "home"), "XDG_STATE_HOME": str(self.tmp / "xdg")})
        env.start()
        self.addCleanup(env.stop)
        for name in ("CLAUDE_CONFIG_DIR", "COS_LEAD_CONFIG"):
            os.environ.pop(name, None)
        self.claude = self.tmp / "home" / ".claude"
        self.claude.mkdir(parents=True)
        (self.claude / "settings.json").write_text(json.dumps({"hooks": {"SessionEnd": [
            {"hooks": [{"type": "command", "command": "cos claim-hook"}]}]}}))
        os.utime(revive.since(), (1000, 1000))
        self.launch(LEAD)
        self.recovered = []
        for p in (mock.patch.object(revive, "tracked", TRACKED),
                  mock.patch.object(revive, "recover", lambda ledger, t, pane, say: self.recovered.append(t["id"]))):
            p.start()
            self.addCleanup(p.stop)

    def launch(self, conv, **record):
        """rex-agents' record of the lead's worker running conv, launched long after this --auto first ran unless
        record says otherwise, and the task naming conv."""
        path = self.tmp / "xdg" / "rex-agents" / "workers" / effects.owner_hash(CHIEF) / "a.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"kind": "claude", "id": conv.split(":")[1],
                                    "launched_at": "2026-12-03T12:53:36Z", **record}))
        self.board["tasks"][0]["fields"]["lead_conversation"] = conv

    def transcript(self, home, mtime=None):
        path = home / "projects" / "-wt" / f"{LEAD.split(':')[1]}.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{}\n")
        if mtime:
            os.utime(path, (mtime, mtime))
        return path

    def test_a_lead_killed_before_it_wrote_a_transcript_is_relaunched_after_the_grace_period_not_resumed(self):
        self.tick()
        self.tick(2)
        self.assertEqual(self.recovered, [])
        self.tick(1)
        self.assertEqual((self.recovered, self.reopened), (["a"], []))

    def test_one_with_a_transcript_an_unknown_or_older_launch_a_refusal_or_a_life_elsewhere_is_not_relaunched(self):
        work = self.tmp / "work"
        cases = [
            ("its transcript is under the task's account, a config cos does not search",
             lambda: (self.board["tasks"][0]["fields"].update(account=str(work)), self.transcript(work)),
             lambda: shutil.rmtree(work)),
            ("launched before this --auto first ran", lambda: self.launch(LEAD, launched_at="1970-01-01T00:10:00Z"),
             lambda: self.launch(LEAD)),
            ("a rex-agents record with no launch time", lambda: self.launch(LEAD, launched_at=None),
             lambda: self.launch(LEAD)),
            ("its PR merged", lambda: self.prs.update(a=(PR, "MERGED")), self.prs.clear),
            ("it exited cleanly", lambda: self.end(LEAD), claim.end_mark(LEAD).unlink),
            ("it runs elsewhere on Reason", lambda: setattr(self, "address", "lp/s-1"),
             lambda: setattr(self, "address", None)),
            ("its process runs", lambda: self.running.add(LEAD), self.running.clear),
            ("a transcript from before this --auto first ran", lambda: self.transcript(self.claude, mtime=500),
             lambda: None),
        ]
        for why, make, undo in cases:
            make()
            self.tick()
            self.tick(5)
            self.assertEqual((self.recovered, self.reopened), ([], []), why)
            undo()
        self.transcript(self.claude)
        self.tick()
        self.tick(3)
        self.assertEqual((self.recovered, self.reopened), ([], ["a"]), "a transcript since then: the resume path")

    def test_a_lead_that_dies_on_every_relaunch_gets_3_in_an_hour_then_one_pop_up_naming_cos_start_recover(self):
        def relaunch(ledger, t, pane, say):
            # Each relaunch is a new conversation, killed before its transcript too.
            self.recovered.append(t["id"])
            self.launch(f"claude-code:{len(self.recovered):08d}-2222-4333-8444-555555555555")
        with mock.patch.object(revive, "recover", relaunch):
            self.tick()
            for _ in range(60):
                self.tick(1)
            self.assertEqual((len(self.recovered), len(self.popups)), (3, 1))
            self.assertIn("cos-x/a, a lead killed before it wrote a transcript, is still down after 3 relaunch",
                          self.popups[0])
            self.assertIn(f"LEDGER_DIR={shlex.quote(str(self.ledger))} cos start --recover a", self.popups[0])
            # Seen live, then killed again before its transcript: it starts over, after the grace period.
            with mock.patch.object(effects, "look", lambda t, live: ("live", None)):
                self.tick(1)
            self.tick(1)
            self.tick(2)
            self.assertEqual(len(self.recovered), 3)
            self.tick(1)
            self.assertEqual(len(self.recovered), 4)


class Recover(unittest.TestCase):
    """recover() against a stub cos-start and a patched husk close: what it runs, as whom, and what it says."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        start = self.tmp / "cos-start"
        start.write_text('#!/bin/sh\nprintf "%s\\n" "$*" "$LEDGER_DIR" "${CLAUDE_CODE_SESSION_ID-}" '
                         '"${LEDGER_AS-unset}" "$COS_INVOKED_AS" >"$BOX/ran"\n[ -e "$BOX/fails" ] || exit 0\n'
                         'echo "cos-start: this session has no Reason address" >&2\n'
                         'echo "cos-start: launch failed: rex-agents: error: Rex is down" >&2\n'
                         'echo "cos-start: command: python3 leadpane.py rex-agents launch --name a" >&2\n'
                         'echo "cos-start: rerun: cos start --recover a" >&2\nexit 1\n')
        start.chmod(0o755)
        self.closed, self.husk_err = [], ""
        for p in (mock.patch.dict(os.environ, {"BOX": str(self.tmp), "LEDGER_AS": "chief",
                                               "CLAUDE_CODE_SESSION_ID": "caller", "COS_INVOKED_AS": "cos revive"}),
                  mock.patch.object(revive, "START", start),
                  mock.patch.object(effects, "close_husk", lambda pane, env=None: (
                      self.closed.append((pane, (self.tmp / "ran").exists())), self.husk_err)[1])):
            p.start()
            self.addCleanup(p.stop)

    def test_it_closes_the_husk_then_runs_cos_start_recover_as_the_tasks_owner_and_says_why_it_failed(self):
        pane, said = {"session": "s", "block": "b"}, []
        revive.recover("/l/cos-x", lead_task(), pane, said.append)
        self.assertEqual(self.closed, [(pane, False)])
        self.assertEqual((self.tmp / "ran").read_text().splitlines(),
                         ["--recover a", "/l/cos-x", CHIEF.split(":")[1], "unset", "cos start"])
        self.assertEqual(said, ["relaunched: cos start --recover a"])
        (self.tmp / "fails").touch()
        revive.recover("/l/cos-x", lead_task(), None, said.append)
        self.assertEqual(said[-1], "failed: cos-start: launch failed: rex-agents: error: Rex is down")
        (self.tmp / "ran").unlink()
        self.husk_err = "closing its husk: Error: rex is down"
        revive.recover("/l/cos-x", lead_task(), pane, said.append)
        self.assertEqual(said[-1], "failed: closing its husk: Error: rex is down")
        self.assertFalse((self.tmp / "ran").exists(), "cos start --recover refuses a lead whose husk rex-agents lists")


NATIVE = CHIEF.split(":")[1]


class ChiefWorld(World):
    """A ledger's Claude Code chief, dead, with its chief.json, transcript and inbox."""

    def setUp(self):
        super().setUp()
        self.board, self.procs_live, self.opened = {"tasks": []}, False, []
        self.ledger, self.home, died = f"{self.tmp}/cos-x", self.tmp / "work", 500_000
        self.transcript = self.home / "projects" / "-repo" / f"{NATIVE}.jsonl"
        self.transcript.parent.mkdir(parents=True)
        self.transcript.write_text("{}\n")
        os.utime(self.transcript, (died, died))
        self.chief({})
        self.at = at = lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
        self.mail = {"n": 4, "task": "a", "from": "a", "to": "driver", "status": "open", "at": at(died + 60)}
        self.inbox = [self.mail, dict(self.mail, n=5, at=at(died - 60)), dict(self.mail, n=6, **{"from": "driver"}),
                      dict(self.mail, n=7, to="human"), dict(self.mail, n=8, status="answered")]
        read_json = effects.read_json
        for p in (mock.patch.object(restart, "alive", lambda pid, start: self.procs_live),
                  mock.patch.object(effects, "read_json", lambda check, *cmd, env=None, timeout=None: (
                      self.inbox if cmd[:2] == ("ledger", "inbox") and env["LEDGER_DIR"] == self.ledger
                      else read_json(check, *cmd, env=env, timeout=timeout))),
                  mock.patch.object(leadpane, "rex", lambda *a, **k: (self.opened.append(a),
                                                                      {"session_id": "session:new"})[1])):
            p.start()
            self.addCleanup(p.stop)

    def chief(self, more):
        rec = {"procs": [{"pid": 4242, "start": "Mon Nov 30 10:00:00 2026"}], "conv": NATIVE, "previous": None,
               "pane": "block:c", "session": None, "cwd": "/repo", "config": str(self.home),
               "args": ["--session-id", NATIVE, "--model", "opus"], "asks": True, **more}
        (Path(self.ledger) / "chief.json").write_text(json.dumps(rec))

    def never(self):
        for minutes in (0, 3, 10, 30):
            self.tick(minutes)
        self.assertEqual((self.opened, self.popups), ([], []))


class Chief(ChiefWorld):
    """The chief pass: a ledger's Claude Code chief that died uncleanly is reopened once a lead wrote to it since."""

    def test_a_chief_dead_with_lead_mail_since_is_reopened_in_a_new_rex_session_after_the_grace_period(self):
        self.tick()
        self.tick(2)
        self.assertEqual(self.opened, [])
        out = self.tick(1)
        text = ("cos: your last session ended uncleanly and leads wrote to you since: 1 open in ledger inbox. "
                "cos serve reopened it; run ledger inbox and act on them.")
        # The prompt rides in the environment, so chief.json's args never keep it for the next reopen; and
        # COS_CHIEF_REVIVE=1 makes cos chief refuse to join a chief that came back since this pass looked.
        line = "cd /repo && " + shlex.join(["env", f"CLAUDE_CONFIG_DIR={self.home}", f"COS_CHIEF_PROMPT={text}",
                                            f"LEDGER_DIR={self.ledger}", "cos", "chief", "--model", "opus", "--resume",
                                            NATIVE])
        self.assertEqual(self.opened, [("new", "cos-x", "--interactive", "--keep-open", "-c", "/repo", "--json", "--",
                                        "env", "COS_CHIEF_REVIVE=1", "zsh", "-c", line)])
        self.assertIn("cos-x chief: reopened in Rex session session:new", out)
        tries = json.loads((self.tmp / ".sessions" / "chief-revives.json").read_text())[self.ledger]["tries"]
        self.assertEqual(tries, [self.t], "its own record, which the lead pass never prunes")

    def test_a_chief_on_the_default_account_reopens_with_no_claude_config_dir(self):
        with mock.patch.object(Path, "home", lambda: self.tmp):
            os.rename(self.home, self.tmp / ".claude")
            self.chief({"config": str(self.tmp / ".claude")})
            self.tick()
            self.tick(3)
        self.assertIn("env -u CLAUDE_CONFIG_DIR 'COS_CHIEF_PROMPT=", self.opened[0][-1])

    def test_a_chief_reopens_on_the_account_its_record_names_even_one_cos_searches_for_no_transcript(self):
        with mock.patch.object(deliver, "transcript_home", lambda n: None):
            self.tick()
            self.tick(3)
        self.assertIn(f"env CLAUDE_CONFIG_DIR={self.home} ", self.opened[0][-1])

    def test_no_record_another_harness_or_a_search_term_is_left_to_cos_chief(self):
        (Path(self.ledger) / "chief.json").write_text("{")
        self.never()
        for more in ({"harness": "codex"}, {"harness": "agy"}, {"conv": "some words"}, {"conv": None}):
            self.chief(more)
            self.never()

    def test_a_record_from_before_cos_kept_its_flags_is_left_to_cos_chief(self):
        # chief.json gained args after the chief's SessionEnd hook: without them its clean exits may be unmarked.
        self.chief({})
        rec = json.loads((Path(self.ledger) / "chief.json").read_text())
        del rec["args"]
        (Path(self.ledger) / "chief.json").write_text(json.dumps(rec))
        self.never()

    def test_lead_mail_since_the_death_keeps_counting_after_a_reopen_writes_the_transcript_until_seen_live(self):
        # Filed in the second the chief died: ledger times are whole seconds.
        os.utime(self.transcript, (500_000.5, 500_000.5))
        self.inbox = [dict(self.mail, at=self.at(500_000))]
        self.tick()
        self.tick(3)
        self.assertEqual(len(self.opened), 1)
        # The reopened chief wrote to its transcript and died before it answered.
        os.utime(self.transcript, (600_000, 600_000))
        self.tick(1)
        self.assertEqual(len(self.opened), 2, "the mail still counts")
        # Seen live, it read the inbox: its next death counts from that death's last write.
        self.procs_live = True
        self.tick(1)
        self.procs_live = False
        for _ in range(30):
            self.tick(1)
        self.assertEqual(len(self.opened), 2)

    def test_a_chief_whose_process_runs_or_that_exited_cleanly_is_not_reopened(self):
        self.procs_live = True
        self.never()
        self.procs_live = False
        self.end(CHIEF)
        self.never()

    def test_a_chief_live_elsewhere_or_unread_on_reason_or_ps_is_not_reopened(self):
        for address, running in (("me/s@m", False), (effects.READ_FAILED, False), (None, True)):
            self.address, self.running = address, {CHIEF} if running else set()
            self.never()
        with mock.patch.object(effects, "running", lambda native: None):
            self.never()

    def test_a_chief_with_no_lead_mail_since_it_died_or_no_transcript_is_not_reopened(self):
        mail, self.inbox = self.inbox, self.inbox[1:]
        self.never()
        # The suggestion box's taskless items (an idea's outcome, a decision's copy) are no lead's mail.
        self.inbox += [dict(self.mail, n=9, task=None, **{"from": "ideas"})]
        self.never()
        self.inbox = None
        self.never()
        self.inbox = mail
        self.transcript.unlink()
        self.never()

    def test_a_chief_that_dies_on_every_reopen_gets_3_in_an_hour_then_one_pop_up_naming_the_line(self):
        self.tick()
        for _ in range(60):
            self.tick(1)
        self.assertEqual((len(self.opened), len(self.popups)), (3, 1))
        self.assertIn("cos-x's chief", self.popups[0])
        self.assertIn(self.opened[0][-1], self.popups[0], "the by-hand line")
        # An unread Reason or process table keeps the stop.
        self.address = effects.READ_FAILED
        self.tick(1)
        self.address = None
        with mock.patch.object(effects, "running", lambda native: None):
            self.tick(1)
        for _ in range(120):
            self.tick(1)
        self.assertEqual((len(self.opened), len(self.popups)), (3, 1))

    def test_a_chief_cos_stopped_reopening_starts_over_once_seen_live_by_its_process_or_on_reason(self):
        for live in ({"procs_live": True}, {"address": "me/s@m"}):
            self.tick()
            for _ in range(40):
                self.tick(1)
            opened = len(self.opened)
            self.__dict__.update(live)
            self.tick(1)
            self.procs_live, self.address = False, None
            self.tick(1)
            self.assertEqual(len(self.opened), opened, "a new death waits the grace period")
            self.tick(3)
            self.assertEqual(len(self.opened), opened + 1, live)

    def test_the_switch_off_reopens_nothing(self):
        (self.tmp / "machine.json").write_text(json.dumps({"reason": "m", "auto_chief_revive": "off"}))
        self.never()

    def test_the_switch_off_reopens_no_held_chief_past_its_reset(self):
        (self.tmp / "machine.json").write_text(json.dumps({"reason": "m", "auto_chief_revive": "off"}))
        self.chief({"config": "/cfg-to", "held": {"until": self.t + 10 * MIN, "config": str(self.home)}})
        self.inbox = []
        self.end(CHIEF)
        for _ in range(20):
            self.tick(1)
        self.assertEqual(self.opened, [])

    def test_a_held_chief_stays_down_until_its_reset_then_reopens_at_once_on_the_config_it_was_held_on(self):
        # cos failover moved it to /cfg-to, where it closed on the human's wait; its transcript is on self.home.
        self.chief({"config": "/cfg-to", "held": {"until": self.t + 10 * MIN, "config": str(self.home)}})
        for _ in range(9):
            self.tick(1)
        self.assertEqual(self.opened, [], "lead mail reopens no held chief before its reset")
        self.inbox = []
        self.end(CHIEF)  # Esc on its copy dialog may end it cleanly
        out = self.tick(1)
        (opened,) = self.opened
        self.assertIn(f"env CLAUDE_CONFIG_DIR={self.home} {shlex.quote('COS_CHIEF_PROMPT=' + revive.HELD_TEXT)} ",
                      opened[-1])
        self.assertIn("cos-x chief: reopened in Rex session session:new", out)


class Asker(World):
    """The asker pass: while a ledger's chief runs in a Rex pane, its asker, when down, is opened beside it, through
    Rex itself (tests/test_side.py's stateful fake, which logs each call)."""

    def setUp(self):
        super().setUp()
        self.board, self.ledger, self.chief_live = {"tasks": []}, f"{self.tmp}/cos-x", True
        self.asker_ps = "Mon Nov 30 11:00:00 2026"  # its recorded pid runs another process now: the asker is down
        self.chief({})
        bin_dir, self.rex_state = self.tmp / "bin", self.tmp / "rex.json"
        bin_dir.mkdir()
        stub(bin_dir, "rex", FAKE_REX.format(python=sys.executable, state=str(self.rex_state)))
        self.tab({"block:side": {"label": "cos-side:cos-x", "fg": "python3.9"}})
        for p in (mock.patch.dict(os.environ, {"PATH": f"{bin_dir}:{os.environ['PATH']}"}),
                  mock.patch.object(restart, "alive", lambda pid, start: self.chief_live)):
            p.start()
            self.addCleanup(p.stop)

    def chief(self, more):
        rec = {"procs": [{"pid": 4242, "start": "Mon Nov 30 10:00:00 2026", "pane": "block:chief"}], "conv": NATIVE,
               "pane": "block:chief", "cwd": "/repo", "config": "/cfg", "args": [], **more}
        (Path(self.ledger) / "chief.json").write_text(json.dumps(rec))

    def tab(self, blocks):
        """The chief's tab: its pane, block:chief, and blocks ({block: {"label": ..., "fg": its program}})."""
        self.rex_state.write_text(json.dumps({"blocks": {"block:chief": {"label": "chief", "fg": "claude"}, **blocks},
                                              "log": []}))

    def rex(self, *verb):
        return [a for a in json.loads(self.rex_state.read_text())["log"] if a[:len(verb)] == list(verb)]

    def close_asker(self):
        """The human closes the asker's pane: its process goes with it."""
        st = json.loads(self.rex_state.read_text())
        st["blocks"] = {b: v for b, v in st["blocks"].items() if v["label"] != "cos-asker:cos-x"}
        self.rex_state.write_text(json.dumps(st))

    def never(self):
        for minutes in (0, 1, 3, 10, 30):
            self.tick(minutes)
        self.assertEqual((self.rex("split"), self.popups), ([], []))

    def test_a_live_chiefs_asker_that_is_down_opens_below_its_side_pane_on_the_next_pass_and_once(self):
        self.tick()
        self.assertEqual(self.rex("split"), [], "first seen down: a pane cos chief just opened records its asker")
        out = self.tick(1)
        split, = self.rex("split")
        self.assertEqual(split, ["split", "-s", "session:s", "-b", "block:side", "--split=below", "--ratio", "50",
                                 "--cwd", "/repo", "--label", "cos-asker:cos-x", "--focus=false", "--json", "--",
                                 "env", "CLAUDE_CONFIG_DIR=/cfg", f"COS_STATE={self.tmp}", f"LEDGER_DIR={self.ledger}",
                                 "cos", "asker"])
        block, = [b for b, v in json.loads(self.rex_state.read_text())["blocks"].items()
                  if v["label"] == "cos-asker:cos-x"]
        self.assertIn(f"cos-x asker: opened {block} beside its chief (block:chief)", out)
        tries = json.loads((self.tmp / ".sessions" / "asker-revives.json").read_text())[self.ledger]["tries"]
        self.assertEqual(tries, [self.t])
        # Its pane runs but its asker has not recorded itself yet: that pane is reused, never a second one.
        self.assertIn(f"cos-x asker: reused {block}", self.tick(1))
        self.asker_ps = "Mon Nov 30 09:00:00 2026"
        for _ in range(60):
            self.tick(1)
        self.assertEqual((len(self.rex("split")), self.popups), (1, []))

    def test_the_chief_revive_switch_off_leaves_the_askers_reopen_on(self):
        (self.tmp / "machine.json").write_text(json.dumps({"reason": "m", "auto_chief_revive": "off"}))
        self.tick()
        self.tick(1)
        self.assertEqual(len(self.rex("split")), 1)

    def test_a_chief_on_any_harness_with_no_side_pane_gets_its_asker_on_its_right(self):
        self.chief({"harness": "codex", "config": None})
        self.tab({})
        self.tick()
        self.tick(1)
        split, = self.rex("split")
        self.assertEqual(split[split.index("-b"):split.index("--cwd")],
                         ["-b", "block:chief", "--split=right", "--ratio", "33"])
        self.assertEqual(split[split.index("--"):],
                         ["--", "env", "-u", "CLAUDE_CONFIG_DIR", f"COS_STATE={self.tmp}", f"LEDGER_DIR={self.ledger}",
                          "cos", "asker"])

    def test_it_reopens_on_the_claude_config_its_asker_recorded_else_its_chiefs(self):
        # A Codex chief records no config, yet cos chief opened its asker on the caller's /cfg-work: it reopens there.
        self.chief({"harness": "codex", "config": None})
        record = Path(self.ledger) / "asker.json"
        record.write_text(json.dumps(dict(json.loads(record.read_text()), config="/cfg-work")))
        self.tick()
        self.tick(1)
        split, = self.rex("split")
        self.assertEqual(split[split.index("--"):],
                         ["--", "env", "CLAUDE_CONFIG_DIR=/cfg-work", f"COS_STATE={self.tmp}",
                          f"LEDGER_DIR={self.ledger}", "cos", "asker"])
        # One that ran on the default account reopens with CLAUDE_CONFIG_DIR unset, though its chief's is /cfg and
        # the pane's shell may set one.
        self.chief({})
        record.write_text(json.dumps(dict(json.loads(record.read_text()), config=None)))
        self.close_asker()
        self.tick(1)
        split = self.rex("split")[-1]
        self.assertEqual(split[split.index("--"):],
                         ["--", "env", "-u", "CLAUDE_CONFIG_DIR", f"COS_STATE={self.tmp}", f"LEDGER_DIR={self.ledger}",
                          "cos", "asker"])

    def test_one_whose_account_cos_failover_holds_capped_opens_on_the_next_uncapped_one_and_all_capped_on_its_own(self):
        record, caps = Path(self.ledger) / "asker.json", self.tmp / ".sessions" / "failover.json"
        record.write_text(json.dumps(dict(json.loads(record.read_text()), config="/cfg-a")))
        caps.parent.mkdir(exist_ok=True)
        caps.write_text(json.dumps({"caps": {"/cfg-a": self.t + 60 * MIN, "/cfg-b": self.t - 1}}))
        env = lambda: (lambda split: split[split.index("--") + 1:split.index(f"COS_STATE={self.tmp}")])(
            self.rex("split")[-1])
        with mock.patch.object(actions, "accounts", lambda: ["/cfg-a", "/cfg-b"]):
            self.tick()
            self.tick(1)
            self.assertEqual(env(), ["env", "CLAUDE_CONFIG_DIR=/cfg-b"], "its reset passed: /cfg-b is uncapped")
            # One on the default account, capped: the next is /cfg-a.
            record.write_text(json.dumps(dict(json.loads(record.read_text()), config=None)))
            caps.write_text(json.dumps({"caps": {"default": self.t + 60 * MIN}}))
            self.close_asker()
            self.tick(1)
            self.assertEqual(env(), ["env", "CLAUDE_CONFIG_DIR=/cfg-a"])
            caps.write_text(json.dumps({"caps": {a: self.t + 60 * MIN for a in ("default", "/cfg-a", "/cfg-b")}}))
            self.close_asker()
            self.tick(5)
            self.assertEqual(env(), ["env", "-u", "CLAUDE_CONFIG_DIR"], "every account capped: the one it recorded")

    def test_it_opens_beside_the_first_live_chief_process_whose_pane_rex_has(self):
        # Two processes run on the chief's ledger: the first outside Rex, or in a pane gone from it, the second in its
        # pane.
        second = {"pid": 4243, "start": "Mon Nov 30 10:05:00 2026", "pane": "block:chief"}
        self.chief({"pane": None, "procs": [{"pid": 4242, "start": "Mon Nov 30 10:00:00 2026", "pane": None}, second]})
        self.tick()
        out = self.tick(1)
        split, = self.rex("split")
        self.assertEqual(split[split.index("-b"):split.index("--cwd")],
                         ["-b", "block:side", "--split=below", "--ratio", "50"])
        self.assertIn("beside its chief (block:chief)", out)
        self.chief({"pane": "block:gone",
                    "procs": [{"pid": 4242, "start": "Mon Nov 30 10:00:00 2026", "pane": "block:gone"}, second]})
        self.close_asker()
        self.assertIn("beside its chief (block:chief)", self.tick(1))
        self.assertEqual(len(self.rex("split")), 2)

    def test_a_chief_pane_rex_answers_with_null_is_passed_over_for_the_next_live_one(self):
        first = {"pid": 4242, "start": "Mon Nov 30 10:00:00 2026", "pane": "block:first"}
        second = {"pid": 4243, "start": "Mon Nov 30 10:05:00 2026", "pane": "block:chief"}
        self.chief({"procs": [first, second]})
        real = leadpane.rex
        null = lambda *args, **kwargs: None if args[:3] == ("session", "inspect", "block:first") else real(*args,
                                                                                                          **kwargs)
        with mock.patch.object(leadpane, "rex", null):  # Rex answers JSON null for the first one's block
            self.tick()
            out = self.tick(1)
        self.assertEqual(len(self.rex("split")), 1)
        self.assertIn("beside its chief (block:chief)", out)

    def test_nothing_opens_for_a_running_asker_a_dead_chief_one_outside_rex_or_gone_from_it_or_an_unread_ps(self):
        self.asker_ps = "Mon Nov 30 09:00:00 2026"
        self.never()
        self.assertEqual(self.rex(), [], "a running asker costs no Rex call")
        self.asker_ps, self.chief_live = "Mon Nov 30 11:00:00 2026", False
        self.never()
        self.chief_live = True
        for pane in (None, "block:gone"):
            self.chief({"pane": pane, "procs": [{"pid": 4242, "start": "Mon Nov 30 10:00:00 2026", "pane": pane}]})
            self.never()
        self.chief({})
        self.asker_ps = None
        self.never()

    def test_a_stop_from_before_the_machine_booted_is_lifted_and_the_grace_counted_from_the_boot(self):
        self.tick()
        for _ in range(60):
            self.close_asker()
            self.tick(1)
        self.assertEqual((len(self.rex("split")), len(self.popups)), (3, 1))
        self.close_asker()
        self.tick(10)
        self.boot = self.t - 5
        self.tick()
        self.assertEqual(len(self.rex("split")), 3, "first seen down since the boot: the grace runs again")
        self.tick(1)
        self.assertEqual((len(self.rex("split")), len(self.popups)), (4, 1))

    def test_an_asker_that_keeps_closing_gets_3_reopens_in_an_hour_then_one_pop_up_then_starts_over_once_it_runs(self):
        self.tick()
        for _ in range(60):
            self.close_asker()
            self.tick(1)
        self.assertEqual((len(self.rex("split")), len(self.popups)), (3, 1))
        self.assertIn("cos-x's asker", self.popups[0])
        self.assertIn(f"cd /repo && env CLAUDE_CONFIG_DIR=/cfg COS_STATE={self.tmp} LEDGER_DIR={self.ledger} cos asker",
                      self.popups[0])
        for _ in range(120):
            self.tick(1)
        self.assertEqual((len(self.rex("split")), len(self.popups)), (3, 1))
        # Started by hand, it runs; closed again, it is reopened on the next pass as before.
        self.asker_ps = "Mon Nov 30 09:00:00 2026"
        self.tick(1)
        self.asker_ps = "Mon Nov 30 11:00:00 2026"
        self.close_asker()
        self.tick(1)
        self.assertEqual(len(self.rex("split")), 3)
        self.tick(1)
        self.assertEqual(len(self.rex("split")), 4)


class Boot(ChiefWorld):
    """A restart: the chief and its leads, one active, one in review with an open PR and one blocked, last wrote their
    transcripts before the machine booted, and no lead wrote to the chief since."""

    def setUp(self):
        super().setUp()
        self.inbox = []
        b, c = "claude-code:b", "claude-code:c"
        self.tasks = {"tasks": [lead_task(), lead_task(id="b", lead="b", state="review",
                                                       fields={"lead_conversation": b, "pr": PR}),
                                lead_task(id="c", lead="c", state="blocked", fields={"lead_conversation": c})]}
        self.prs = {"b": (PR, "OPEN")}
        self.leads = {LEAD, b, c}

    def restart(self, *seen):
        """Passes a minute apart that each saw the chief live or dead, with no lead at work, then a restart."""
        self.boot, self.board, self.written = 100.0, {"tasks": []}, {}
        (self.tmp / ".sessions" / "chief-revives.json").unlink(missing_ok=True)
        for what in seen:
            self.procs_live = what == "live"
            self.tick(1)
        self.procs_live, self.board = False, self.tasks
        self.t += 10 * MIN
        self.boot = self.t - 20
        self.written = {c: self.boot - 60 for c in self.leads}

    def test_passes_that_cannot_read_rex_reason_or_ps_spend_nothing_then_every_session_comes_back(self):
        self.restart("live")
        for unread in (mock.patch.object(effects, "live_workers", lambda env=None, timeout=None: None),
                       mock.patch.object(effects, "conversation_address", lambda conv, timeout=60: effects.READ_FAILED),
                       mock.patch.object(effects, "running", lambda native: None)):
            with unread, mock.patch("sys.stderr", io.StringIO()), redirect_stdout(io.StringIO()):
                for _ in range(3):
                    revive.main(["--auto"])
                    self.t += MIN
        self.assertEqual((self.reopened, self.opened, self.popups), ([], [], []))
        for name in ("revives.json", "chief-revives.json"):
            self.assertEqual([r for r in revive.peek(name).values() if r.get("tries")], [], name)
        self.tick()
        self.assertEqual(sorted(self.reopened), ["a", "b", "c"], "the leads at once: Rex never reruns their commands")
        self.assertTrue(all("machine restarted" in text for text in self.texts), self.texts)
        self.assertEqual([r["tries"] for r in revive.peek("revives.json").values()], [[self.t]] * 3)
        self.tick(2)
        self.assertEqual(self.opened, [], "the chief waits the grace period: Rex may resume it in its own pane")
        self.tick(1)
        self.assertEqual(len(self.opened), 1)
        self.assertIn("COS_CHIEF_PROMPT=cos: this machine restarted", self.opened[0][-1])
        self.assertIn("Run ledger board and ledger inbox", self.opened[0][-1])
        self.assertEqual(revive.peek("chief-revives.json")[self.ledger]["tries"], [self.t])

    def test_a_chief_that_died_with_the_machine_stays_down_once_rex_resumed_it_and_after_that_dies(self):
        self.restart("live")
        self.untracked = self.leads
        self.tick()
        self.tick(2)
        self.running = {CHIEF}  # Rex reran claude --resume in the chief's restored pane
        for _ in range(10):
            self.tick(1)
        # Live since the boot, it died since: no longer the machine's death, so only lead mail reopens it.
        self.running = set()
        for _ in range(10):
            self.tick(1)
        self.assertEqual((self.opened, self.popups), ([], []))

    def test_a_chief_seen_dead_or_never_seen_live_before_the_restart_comes_back_only_for_lead_mail(self):
        self.untracked = self.leads
        for seen in ((), ("dead",), ("live", "dead")):
            self.restart(*seen)
            self.never()
        self.inbox = [self.mail]
        self.tick()
        self.tick(3)
        self.assertEqual(len(self.opened), 1)
        self.assertIn("leads wrote to you since: 1 open in ledger inbox", self.opened[0][-1])

    def test_a_chief_that_died_with_the_machine_stays_down_while_no_lead_is_at_work_or_its_ledger_is_unread(self):
        self.restart("live")
        for board in ({"tasks": [lead_task(state="done"), lead_task(id="b", lead="b", state="todo")]}, None):
            self.board = board
            self.never()
        self.board = {"tasks": [lead_task(state="blocked")]}
        self.tick(1)
        self.tick(3)
        self.assertEqual(len(self.opened), 1)


class Tracked(unittest.TestCase):
    def test_only_a_claude_session_written_since_this_auto_first_ran_is_tracked(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp)
        native = LEAD.split(":")[1]
        transcript = tmp / "home" / "projects" / "-wt" / f"{native}.jsonl"
        transcript.parent.mkdir(parents=True)
        transcript.write_text("{}\n")
        os.utime(transcript, (1000, 1000))
        # The marker of an --auto that resumed only active no-PR leads, from before the transcript: an upgrade starts
        # the clock again, so a lead in review, blocked or with a PR that died since then is not resumed now.
        old = tmp / ".sessions" / "revive-since"
        old.parent.mkdir(parents=True)
        old.touch()
        os.utime(old, (500, 500))
        with mock.patch.dict(os.environ, {"COS_STATE": str(tmp)}), \
                mock.patch.object(deliver, "transcript_home", lambda n: str(tmp / "home")):
            os.environ.pop("LEDGER_DIR", None)
            (tmp / "home" / "settings.json").write_text(json.dumps({"hooks": {"SessionEnd": [
                {"hooks": [{"type": "command", "command": "cos claim-hook"}]}]}}))
            with mock.patch.object(effects, "live_workers", lambda env=None, timeout=None: []):
                self.assertEqual(revive.main(["--auto"]), 0)
            self.assertIsNone(revive.tracked(LEAD), "ended before this --auto first ran")
            self.assertTrue((tmp / ".sessions" / "revive-all-leads-since").exists())
            transcript.touch()
            self.assertEqual(revive.tracked(LEAD), transcript.stat().st_mtime,
                             "written after the first pass, then died: when it last wrote")
            (tmp / "home" / "settings.json").write_text("{}")
            self.assertFalse(revive.tracked(LEAD), "a config with no SessionEnd hook records no clean exit")
            (tmp / "home" / "settings.json").write_text(json.dumps({"hooks": {"SessionEnd": [
                {"hooks": [{"type": "command", "command": "cos claim-hook"}]}]}}))
            self.assertFalse(revive.tracked(f"codex:{native}"))
            transcript.unlink()
            self.assertFalse(revive.tracked(LEAD))



class Externals(unittest.TestCase):
    """live_workers, booted, running and popup against stub rex-agents and reason-network and this machine."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        reason = self.bin / "reason-network"
        reason.write_text('#!/bin/sh\necho "$*" >>"$BOX/reason.log"; case $1 in who) cat "$BOX/who.json" ;; '
                          'send) [ ! -e "$BOX/send-fails" ] ;; esac\n')
        reason.chmod(0o755)
        env = mock.patch.dict(os.environ, {"PATH": f"{self.bin}:{os.environ['PATH']}", "BOX": str(self.tmp)})
        (self.tmp / "who.json").write_text(json.dumps({"person": "me", "sessions": []}))
        env.start()
        self.addCleanup(env.stop)

    def test_live_workers_says_why_rex_agents_could_not_be_read(self):
        stub = self.bin / "rex-agents"
        for body, why in (("echo 'Error: rex is down' >&2; echo 'at /x' >&2; exit 3",
                           "exit status 3: Error: rex is down at /x"),
                          ("echo 'rex-agents 1.0'", "printed no worker list: 'rex-agents 1.0'"),
                          ("exec sleep 3", "timed out after 1 s")):
            stub.write_text(f"#!/bin/sh\n{body}\n")
            stub.chmod(0o755)
            with mock.patch.object(effects, "REX_STATUS_S", 1), mock.patch("sys.stderr", io.StringIO()) as err:
                self.assertIsNone(effects.live_workers())
            self.assertEqual(err.getvalue(), f"cos: rex-agents status --all {why}\n")
        stub.write_text("#!/bin/sh\necho '{\"workers\": [{\"name\": \"a\", \"owner\": \"h\"}, 7]}'\n")
        with mock.patch("sys.stderr", io.StringIO()) as err:
            self.assertEqual(effects.live_workers(), [{"name": "a", "owner": "h", "session": "", "block": ""}])
        self.assertEqual(err.getvalue(), "")

    def test_booted_is_when_this_machine_booted_and_none_when_unread(self):
        import re
        import subprocess
        if sys.platform == "darwin":
            out = subprocess.run(["sysctl", "-n", "kern.boottime"], check=True, capture_output=True, text=True).stdout
            want = int(re.search(r"sec = (\d+)", out)[1])
        else:
            want = time.time() - float(Path("/proc/uptime").read_text().split()[0])
        self.assertAlmostEqual(revive.booted(), want, delta=2)
        with mock.patch.object(sys, "platform", "linux"), mock.patch("builtins.open", side_effect=OSError("denied")):
            self.assertIsNone(revive.booted())

    def test_running_matches_the_id_as_a_whole_argument_not_a_path(self):
        native = LEAD.split(":")[1]
        for line, want in ((f"claude --resume {native}", True), (f"tail -f /h/.claude/projects/-w/{native}.jsonl", False)):
            with mock.patch.object(effects, "run", lambda *a, **k: (True, f"zsh\n{line}\n", "")):
                self.assertEqual(effects.running(native), want, line)
        with mock.patch.object(effects, "run", lambda *a, **k: (False, "", "ps: denied")):
            self.assertIsNone(effects.running(native))


    def test_popup_notifies_this_machines_person_and_reports_a_failed_send(self):
        with mock.patch.object(effects, "REASON", str(self.bin / "reason-network")), \
                mock.patch.object(revive.deliver.machine, "notify_to", lambda: None):
            self.assertTrue(revive.popup("cos: stuck"))
            (self.tmp / "send-fails").touch()
            self.assertFalse(revive.popup("cos: stuck"))
        self.assertIn("send --notify me cos: stuck", (self.tmp / "reason.log").read_text())


if __name__ == "__main__":
    unittest.main()
