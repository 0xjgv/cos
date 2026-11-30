"""`cos revive --auto` (cos/bin/revive.py), which `cos serve` runs each minute: whom it resumes, when, and when it
stops and pops up the human. Rex, rex-agents, Reason, the ledger and the clock are patched; nothing real runs."""
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cos" / "bin"))
import claim  # noqa: E402
import deliver  # noqa: E402
import effects  # noqa: E402
import revive  # noqa: E402

CHIEF = "claude-code:c0c0c0c0-2222-4333-8444-555555555555"
OTHER = "claude-code:0e0e0e0e-2222-4333-8444-555555555555"
LEAD = "claude-code:1ead1ead-2222-4333-8444-555555555555"
PR = "https://github.com/o/r/pull/7"
MIN = 60


def lead_task(**kw):
    t = {"id": "a", "lead": "a", "state": "active", "updated": "2026-11-30T10:00:00Z",
         "fields": {"owner": CHIEF, "lead_conversation": LEAD, "parent_pane": "block:chief"}}
    t["fields"].update(kw.pop("fields", {}))
    return {**t, **kw}


class Auto(unittest.TestCase):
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
        self.items = []
        self.chief_at = "gone"
        self.address = None
        self.untracked, self.branch_pr, self.popup_ok, self.opened = set(), False, True, None
        self.running, self.known = set(), {CHIEF, OTHER}
        self.reopened, self.chiefs, self.popups = [], [], []
        patches = [
            mock.patch.object(effects, "live_workers", lambda env=None: []),
            mock.patch.object(effects, "read_board", lambda env=None: self.board),
            mock.patch.object(effects, "conversation_address", lambda conv, timeout=60: self.address),
            mock.patch.object(effects, "pr_state", side_effect=AssertionError("--auto reads no PR")),
            mock.patch.object(revive, "now", lambda: self.t),
            mock.patch.object(revive, "inbox", lambda env: self.items),
            mock.patch.object(revive, "reopen", lambda ledger, t, pane, text, say: self.reopened.append(t["id"])),
            mock.patch.object(revive, "chief_resume", lambda ledger, conv, packet: (
                self.chiefs.append((conv, packet)), (True, "ok", self.opened))[1]),
            mock.patch.object(revive, "popup", lambda text: (self.popups.append(text), self.popup_ok)[1]),
            mock.patch.object(deliver, "where", lambda conv, pane: (
                self.chief_at(conv, pane) if callable(self.chief_at) else self.chief_at, None)),
            mock.patch.object(revive, "tracked", lambda conv: conv not in self.untracked),
            mock.patch.object(effects, "branch_has_pr", lambda t, timeout=30: self.branch_pr),
            mock.patch.object(effects, "running", lambda native: any(native in c for c in self.running)),
            mock.patch.object(revive, "registered", lambda ledger: self.known),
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

    def test_a_lead_with_a_pr_or_not_active_is_left_to_its_wakes_or_its_chief(self):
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
        with mock.patch.object(revive, "inbox", lambda env: None):
            self.tick(1)
        for _ in range(30):
            self.tick(1)
        self.assertEqual((len(self.reopened), len(self.popups)), (3, 1))

    def test_a_ledger_that_fails_keeps_the_tries_another_made(self):
        other = self.tmp / "cos-y"
        other.mkdir()
        (other / "events.jsonl").write_text("")
        boards = {"cos-x": self.board, "cos-y": {"tasks": [{"id": "b", "state": "active"}]}}
        with mock.patch.object(effects, "read_board", lambda env=None: boards[Path(env["LEDGER_DIR"]).name]), \
                mock.patch.object(revive, "inbox", lambda env: [self.item(20)] if "cos-y" in env["LEDGER_DIR"] else []), \
                mock.patch.object(revive, "chiefs", side_effect=RuntimeError("boom")):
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

    def item(self, age_min, to="driver", n=12):
        at = self.t - age_min * MIN
        import datetime
        return {"n": n, "task": "a", "to": to, "status": "open", "text": "need a call on X",
                "at": datetime.datetime.fromtimestamp(at, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}

    def test_a_chief_that_died_uncleanly_is_resumed_when_a_driver_item_waits_over_15_minutes(self):
        self.board = {"tasks": [lead_task(fields={"pr": PR})]}
        self.items = [self.item(14)]
        self.tick()
        self.assertEqual(self.chiefs, [])
        self.items = [self.item(16), self.item(30, to="a", n=13)]
        self.tick()
        self.assertEqual(len(self.chiefs), 1)
        conv, packet = self.chiefs[0]
        self.assertEqual(conv, CHIEF)
        self.assertIn("#12 on a: need a call on X", packet)
        self.assertNotIn("#13", packet)

    def test_a_stopped_chief_stays_stopped_through_an_unread_inbox(self):
        self.board = {"tasks": [lead_task(fields={"pr": PR})]}
        self.items = [self.item(20)]
        for _ in range(30):
            self.tick(1)
        self.assertEqual((len(self.chiefs), len(self.popups)), (3, 1))
        with mock.patch.object(revive, "inbox", lambda env: None):
            self.tick(1)
        for _ in range(30):
            self.tick(1)
        self.assertEqual((len(self.chiefs), len(self.popups)), (3, 1))

    def test_a_stopped_chief_stays_stopped_after_its_items_are_answered_and_a_new_one_waits(self):
        self.board = {"tasks": [lead_task(fields={"pr": PR})]}
        self.items = [self.item(20)]
        for _ in range(30):
            self.tick(1)
        self.assertEqual((len(self.chiefs), len(self.popups)), (3, 1))
        self.items = []
        self.tick(1)
        self.items = [self.item(20, n=14)]
        for _ in range(30):
            self.tick(1)
        self.assertEqual((len(self.chiefs), len(self.popups)), (3, 1))

    def test_a_chief_live_elsewhere_or_clean_or_with_nothing_waiting_is_not_resumed(self):
        self.board = {"tasks": [lead_task(fields={"pr": PR})]}
        for at in ("live", "elsewhere", "unknown"):
            self.chief_at, self.items = at, [self.item(20)]
            self.tick()
        self.chief_at, self.items = "gone", [self.item(20, to="a")]
        self.tick()
        self.end(CHIEF)
        self.items = [self.item(20)]
        self.tick()
        self.assertEqual(self.chiefs, [])

    def test_a_chief_is_the_owner_of_a_task_never_a_lead(self):
        sub = lead_task(id="b", lead="b", fields={"owner": LEAD, "lead_conversation": "claude-code:b"})
        want = {CHIEF: ("block:chief", [{"task": "b"}])}
        self.assertEqual(revive.chiefs({"tasks": [lead_task(), sub]}, [{"task": "b"}], {CHIEF}), want)
        self.assertEqual(revive.chiefs({"tasks": [lead_task(), sub]}, [{"task": "b"}], set()), {},
                         "an owner cos chief did not start is no chief")
        # A lead known only by its rex-agents record is a lead too.
        old = lead_task(fields={"lead_conversation": ""})
        with mock.patch.object(revive, "worker_conversation", lambda owner, name: LEAD if name == "a" else None):
            self.assertEqual(revive.chiefs({"tasks": [old, sub]}, [{"task": "b"}], {CHIEF}), want)

    def test_each_item_goes_to_its_own_chief_and_a_taskless_one_to_its_senders(self):
        other = OTHER
        b = lead_task(id="b", lead="b", fields={"owner": other, "lead_conversation": "claude-code:b",
                                                "parent_pane": "block:other"})
        items = [{"task": "a", "n": 1}, {"task": None, "from": "b", "n": 2}, {"task": None, "from": "heartbeat", "n": 3}]
        self.assertEqual(revive.chiefs({"tasks": [lead_task(), b]}, items, {CHIEF, OTHER}),
                         {CHIEF: ("block:chief", [items[0]]), other: ("block:other", [items[1]])})

    def test_a_live_chief_does_not_hold_back_another_dead_one(self):
        other = OTHER
        b = lead_task(id="b", lead="b", fields={"owner": other, "lead_conversation": "claude-code:b", "pr": PR})
        self.board = {"tasks": [lead_task(fields={"pr": PR}), b]}
        self.items = [self.item(20, n=1), dict(self.item(20, n=2), task="b")]
        self.chief_at = lambda conv, pane: "live" if conv == CHIEF else "gone"
        self.tick()
        self.assertEqual([c for c, _ in self.chiefs], [other])
        self.assertIn("#2 on b", self.chiefs[0][1])
        self.assertNotIn("#1 on a", self.chiefs[0][1])

    def test_a_reopened_chief_is_looked_for_in_its_new_pane(self):
        self.board = {"tasks": [lead_task(fields={"pr": PR})]}
        self.items = [self.item(20)]
        self.opened = "block:new"
        self.chief_at = lambda conv, pane: "live" if pane == "block:new" else "gone"
        for _ in range(10):
            self.tick(1)
        self.assertEqual(len(self.chiefs), 1)

    def test_an_untracked_session_is_never_resumed(self):
        self.untracked = {LEAD, CHIEF}
        self.board = {"tasks": [lead_task()]}
        self.items = [self.item(20)]
        for _ in range(10):
            self.tick(1)
        self.assertEqual((self.reopened, self.chiefs), ([], []))

    def test_a_lead_whose_branch_has_a_pr_or_cannot_be_read_is_not_resumed(self):
        for has in (True, None):
            self.branch_pr = has
            for _ in range(10):
                self.tick(1)
        self.assertEqual(self.reopened, [])

    def test_an_unregistered_owner_is_never_resumed_as_chief(self):
        self.known = set()
        self.board = {"tasks": [lead_task(fields={"pr": PR})]}
        self.items = [self.item(20)]
        for _ in range(10):
            self.tick(1)
        self.assertEqual(self.chiefs, [])

    def test_a_session_whose_process_runs_is_live_however_rex_and_reason_read(self):
        self.running = {LEAD, CHIEF}
        self.board = {"tasks": [lead_task()]}
        self.items = [self.item(20)]
        for _ in range(10):
            self.tick(1)
        self.assertEqual((self.reopened, self.chiefs), ([], []))

    def test_a_stopped_chief_started_by_hand_while_nothing_waits_starts_over(self):
        self.board = {"tasks": [lead_task(fields={"pr": PR})]}
        self.items = [self.item(20)]
        for _ in range(30):
            self.tick(1)
        self.assertEqual((len(self.chiefs), len(self.popups)), (3, 1))
        self.items, self.running = [], {CHIEF}
        self.tick(1)
        self.running, self.items = set(), [self.item(20, n=15)]
        self.tick(1)
        self.assertEqual(len(self.chiefs), 4)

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



class ChiefResume(unittest.TestCase):
    def test_it_reopens_cos_chief_on_its_ledger_in_the_transcripts_last_cwd(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp)
        native = CHIEF.split(":")[1]
        home, cwd = tmp / ".claude-work", tmp / "repo"
        cwd.mkdir()
        (home / "projects" / "-repo").mkdir(parents=True)
        (home / "projects" / "-repo" / f"{native}.jsonl").write_text(
            json.dumps({"cwd": "/old"}) + "\n" + json.dumps({"cwd": str(cwd)}) + "\n" + json.dumps({"x": 1}) + "\n")
        tabs = []
        with mock.patch.object(deliver, "transcript_home", lambda n: str(home)), \
                mock.patch.object(deliver, "open_tab", lambda conv, where, argv: tabs.append((conv, where, argv))):
            self.assertEqual(revive.chief_resume("/s/cos-x", CHIEF, "items wait")[0], True)
            # A last record over the first read window is read whole.
            path = home / "projects" / "-repo" / f"{native}.jsonl"
            path.write_text(json.dumps({"cwd": "/old"}) + "\n" + json.dumps({"cwd": str(cwd), "big": "x" * 200000}) + "\n")
            self.assertEqual(revive.transcript_cwd(str(home), native), str(cwd))
            self.assertEqual(tabs, [(CHIEF, str(cwd), ["/usr/bin/env", f"CLAUDE_CONFIG_DIR={home}", "LEDGER_DIR=/s/cos-x",
                                                       "cos", "chief", "--resume", native, "items wait"])])
        with mock.patch.object(deliver, "transcript_home", lambda n: None):
            self.assertEqual(revive.chief_resume("/s/cos-x", CHIEF, "p")[0], False)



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
        for prs, want in (([], False), ([{"state": "MERGED", "headRefOid": "0" * 40}], False),
                          ([{"state": "OPEN", "headRefOid": "0" * 40}], True),
                          ([{"state": "CLOSED", "headRefOid": head}], True), (None, None)):
            path = self.tmp / "prs.json"
            path.write_text(json.dumps(prs)) if prs is not None else path.unlink(missing_ok=True)
            self.assertEqual(effects.branch_has_pr(t), want, prs)
        self.assertIn("pr list -R o/r --head feat-a --state all --json state,headRefOid",
                      (self.tmp / "gh.log").read_text())
        self.assertIsNone(effects.branch_has_pr(lead_task()), "no worktree or branch: unknown")

    def test_popup_notifies_this_machines_person_and_reports_a_failed_send(self):
        with mock.patch.object(effects, "REASON", str(self.bin / "reason-network")), \
                mock.patch.object(revive.machine, "notify_to", lambda: None):
            self.assertTrue(revive.popup("cos: stuck"))
            (self.tmp / "send-fails").touch()
            self.assertFalse(revive.popup("cos: stuck"))
        self.assertIn("send --notify me cos: stuck", (self.tmp / "reason.log").read_text())


if __name__ == "__main__":
    unittest.main()
