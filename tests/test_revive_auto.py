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
import asker  # noqa: E402
import claim  # noqa: E402
import deliver  # noqa: E402
import effects  # noqa: E402
import leadpane  # noqa: E402
import restart  # noqa: E402
import revive  # noqa: E402
from test_side import FAKE_REX, stub  # noqa: E402  (the stateful fake Rex: a split adds its labelled pane)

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
        self.untracked, self.branch_pr, self.popup_ok = set(), False, True
        self.running = set()
        self.reopened, self.popups = [], []
        # The ledger's asker runs: ps reads the start time its record holds. Asker sets it down.
        self.asker_ps = "Mon Nov 30 09:00:00 2026"
        (self.ledger / "asker.json").write_text(json.dumps({"procs": [{"pid": 777, "start": self.asker_ps}]}))
        patches = [
            mock.patch.object(asker, "lstart", lambda pid, timeout=None: self.asker_ps),
            mock.patch.object(effects, "live_workers", lambda env=None: []),
            mock.patch.object(effects, "read_board", lambda env=None: self.board),
            mock.patch.object(effects, "conversation_address", lambda conv, timeout=60: self.address),
            mock.patch.object(effects, "pr_state", side_effect=AssertionError("--auto reads no PR")),
            mock.patch.object(revive, "now", lambda: self.t),
            mock.patch.object(revive, "reopen", lambda ledger, t, pane, text, say: self.reopened.append(t["id"])),
            mock.patch.object(revive, "popup", lambda text: (self.popups.append(text), self.popup_ok)[1]),
            mock.patch.object(revive, "tracked", lambda conv: conv not in self.untracked),
            mock.patch.object(effects, "branch_has_pr", lambda t, timeout=30: self.branch_pr),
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

    def test_a_lead_with_a_pr_or_not_active_is_left_to_its_wakes_or_its_chief_by_hand(self):
        cases = [lead_task(fields={"pr": PR}), lead_task(state="review"), lead_task(state="blocked"),
                 lead_task(state="done"), lead_task(state="dropped")]
        for t in cases:
            self.board = {"tasks": [t]}
            self.tick()
            self.tick(20)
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
        with mock.patch.object(effects, "live_workers", lambda env=None: [{"name": "a", "owner": "x"}]), \
                mock.patch.object(revive, "look", lambda t, live: ("live", None)):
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
        with mock.patch.object(revive, "look", lambda t, live: ("failed", "its pane cannot be read")):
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
        look = revive.look

        def boom(t, live):
            if t["id"] == "b":
                raise RuntimeError("boom")
            return look(t, live)
        with mock.patch.object(effects, "read_board", lambda env=None: boards[Path(env["LEDGER_DIR"]).name]), \
                mock.patch.object(revive, "look", boom):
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
        with mock.patch.object(revive, "look", lambda t, live: ("live", None)):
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

    def test_a_lead_whose_branch_has_a_pr_or_cannot_be_read_is_not_resumed(self):
        for has in (True, None):
            self.branch_pr = has
            for _ in range(10):
                self.tick(1)
        self.assertEqual(self.reopened, [])


    def test_a_session_whose_process_runs_is_live_however_rex_and_reason_read(self):
        self.running = {LEAD}
        for _ in range(10):
            self.tick(1)
        self.assertEqual(self.reopened, [])


    def test_a_lead_whose_branch_pr_appears_uses_no_try(self):
        self.branch_pr = True
        self.tick()
        for _ in range(10):
            self.tick(1)
        self.branch_pr = False
        self.tick(1)
        self.assertEqual(self.reopened, ["a"])
        self.tick(1)
        self.assertEqual(self.reopened, ["a", "a"], "the first try came only now, so the retry waits one minute")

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

    def test_a_pr_that_appears_after_the_third_resume_stops_nothing_and_pops_up_nobody(self):
        self.tick()
        for _ in range(10):
            self.tick(1)
        self.assertEqual((len(self.reopened), len(self.popups)), (3, 0))
        self.branch_pr = True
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

    def test_a_pending_pop_up_is_not_sent_once_the_branch_has_a_pr(self):
        self.popup_ok = False
        self.tick()
        for _ in range(30):
            self.tick(1)
        sent = len(self.popups)
        self.branch_pr = True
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


NATIVE = CHIEF.split(":")[1]


class Chief(World):
    """The chief pass: a ledger's Claude Code chief that died uncleanly is reopened once a lead wrote to it since."""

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
                                 "env", f"LEDGER_DIR={self.ledger}", "CLAUDE_CONFIG_DIR=/cfg", "cos", "asker"])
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

    def test_a_chief_on_any_harness_with_no_side_pane_gets_its_asker_on_its_right(self):
        self.chief({"harness": "codex", "config": None})
        self.tab({})
        self.tick()
        self.tick(1)
        split, = self.rex("split")
        self.assertEqual(split[split.index("-b"):split.index("--cwd")],
                         ["-b", "block:chief", "--split=right", "--ratio", "33"])
        self.assertEqual(split[split.index("--"):], ["--", "env", f"LEDGER_DIR={self.ledger}", "cos", "asker"])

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

    def test_an_asker_that_keeps_closing_gets_3_reopens_in_an_hour_then_one_pop_up_then_starts_over_once_it_runs(self):
        self.tick()
        for _ in range(60):
            self.close_asker()
            self.tick(1)
        self.assertEqual((len(self.rex("split")), len(self.popups)), (3, 1))
        self.assertIn("cos-x's asker", self.popups[0])
        self.assertIn(f"cd /repo && env LEDGER_DIR={self.ledger} CLAUDE_CONFIG_DIR=/cfg cos asker", self.popups[0])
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


class Tracked(unittest.TestCase):
    def test_only_a_claude_session_written_since_auto_first_ran_is_tracked(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp)
        native = LEAD.split(":")[1]
        transcript = tmp / "home" / "projects" / "-wt" / f"{native}.jsonl"
        transcript.parent.mkdir(parents=True)
        transcript.write_text("{}\n")
        os.utime(transcript, (1000, 1000))
        with mock.patch.dict(os.environ, {"COS_STATE": str(tmp)}), \
                mock.patch.object(deliver, "transcript_home", lambda n: str(tmp / "home")):
            os.environ.pop("LEDGER_DIR", None)
            (tmp / "home" / "settings.json").write_text(json.dumps({"hooks": {"SessionEnd": [
                {"hooks": [{"type": "command", "command": "cos claim-hook"}]}]}}))
            with mock.patch.object(effects, "live_workers", lambda env=None: []):
                self.assertEqual(revive.main(["--auto"]), 0)
            self.assertFalse(revive.tracked(LEAD), "ended before --auto first ran")
            self.assertTrue((tmp / ".sessions" / "revive-since").exists())
            transcript.touch()
            self.assertTrue(revive.tracked(LEAD), "written after the first pass, then died")
            (tmp / "home" / "settings.json").write_text("{}")
            self.assertFalse(revive.tracked(LEAD), "a config with no SessionEnd hook records no clean exit")
            (tmp / "home" / "settings.json").write_text(json.dumps({"hooks": {"SessionEnd": [
                {"hooks": [{"type": "command", "command": "cos claim-hook"}]}]}}))
            self.assertFalse(revive.tracked(f"codex:{native}"))
            transcript.unlink()
            self.assertFalse(revive.tracked(LEAD))



class Externals(unittest.TestCase):
    """branch_has_pr and popup against stub gh, git and reason-network."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        for name, body in (("gh", 'echo "$*" >>"$BOX/gh.log"; [ "$1 $2" = "auth token" ] && exit 1; '
                                  '[ -e "$BOX/prs.json" ] && cat "$BOX/prs.json" || exit 1'),
                           ("reason-network", 'echo "$*" >>"$BOX/reason.log"; case $1 in '
                                              'who) cat "$BOX/who.json" ;; '
                                              'send) [ ! -e "$BOX/send-fails" ] ;; esac')):
            (self.bin / name).write_text(f"#!/bin/sh\n{body}\n")
            (self.bin / name).chmod(0o755)
        env = mock.patch.dict(os.environ, {"PATH": f"{self.bin}:{os.environ['PATH']}", "BOX": str(self.tmp)})
        (self.tmp / "who.json").write_text(json.dumps({"person": "me", "sessions": []}))
        env.start()
        self.addCleanup(env.stop)

    def test_branch_has_pr_counts_an_open_pr_or_one_at_the_worktree_head(self):
        import subprocess
        wt = self.tmp / "wt"
        run = lambda *a: subprocess.run(["git", "-C", str(wt), *a], check=True, capture_output=True, text=True).stdout
        subprocess.run(["git", "init", "-q", str(wt)], check=True)
        run("remote", "add", "origin", "https://github.com/o/r.git")
        run("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "x")
        head = run("rev-parse", "HEAD").strip()
        t = lead_task(fields={"worktree": str(wt), "branch": "feat-a"})
        mine = {"headRepository": {"name": "r"}, "headRepositoryOwner": {"login": "O"}}
        fork = {"headRepository": {"name": "r"}, "headRepositoryOwner": {"login": "someone"}}
        for prs, want in (([], False), ([dict(mine, state="MERGED", headRefOid="0" * 40)], False),
                          ([dict(mine, state="OPEN", headRefOid="0" * 40)], True),
                          ([dict(mine, state="CLOSED", headRefOid=head)], True),
                          ([dict(fork, state="OPEN", headRefOid="0" * 40)], False), (None, None)):
            path = self.tmp / "prs.json"
            path.write_text(json.dumps(prs)) if prs is not None else path.unlink(missing_ok=True)
            self.assertEqual(effects.branch_has_pr(t), want, prs)
        self.assertIn("pr list -R o/r --head feat-a --state all --json url,state,headRefOid,headRepository,headRepositoryOwner",
                      (self.tmp / "gh.log").read_text())
        self.assertIs(effects.branch_has_pr(lead_task()), False, "no worktree or branch: no PR to find, as lead_pr")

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
