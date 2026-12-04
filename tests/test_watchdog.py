"""`cos watchdog` (cos/bin/watchdog.py): which no-PR leads it watches, when each kind of quiet opens an incident, and
whom it tells: the lead, then its chief, then the human. The ledger is the package's own; Rex, rex-agents and Reason
are stub commands, the Claude Code registry and transcripts are files in a temp config, and the clock is patched."""
import hashlib
import io
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "cos" / "bin"))
import effects  # noqa: E402
import identities  # noqa: E402
import watchdog  # noqa: E402

CHIEF = "claude-code:c0c0c0c0-2222-4333-8444-555555555555"  # the task's owner, the chief that started the lead
SID = "1ead1ead-2222-4333-8444-555555555555"
LEAD = f"claude-code:{SID}"
PID = 4242
LEAD_AT, CHIEF_AT, HUMAN = "me/lead-a@m", "me/chief@m", "notify:the-human"
MIN = 60
# Reason: who answers per conversation (who-<native id>) and fails for a native id listed in who-fails; send logs
# "<to>\t<text>", fails for an address listed in send-fails, and says queued for one listed in queued, else accepted;
# --notify fails while popup-fails exists.
REASON = r"""#!/bin/sh
case "$1" in
  who) grep -qxF "$CLAUDE_CODE_SESSION_ID$CODEX_THREAD_ID" {t}/who-fails 2>/dev/null && exit 1
       f="{t}/who-$CLAUDE_CODE_SESSION_ID$CODEX_THREAD_ID"
       if [ -e "$f" ]; then cat "$f"; else echo '{{"person": "the-human", "sessions": []}}'; fi ;;
  send) if [ "$2" = --notify ]; then
          printf 'notify:%s\t%s\n' "$3" "$4" >>{t}/sent
          [ -e {t}/popup-fails ] && exit 1
          echo "→ $3: notified"; exit 0
        fi
        printf '%s\t%s\n' "$2" "$3" >>{t}/sent
        grep -qxF "$2" {t}/send-fails 2>/dev/null && exit 1
        if grep -qxF "$2" {t}/queued 2>/dev/null; then
          echo "→ $2: queued: last seen 5s ago; unread mail is dropped after about 23h if it stays offline"
        else
          echo "→ $2: accepted by the delivery adapter; waiting for its handoff acknowledgment"
        fi ;;
  *) exit 1 ;;
esac
"""


class Restate(BaseHTTPRequestHandler):
    """restate-server's ingress alone, as every machine but the orchestrator reaches it: PR.get answers the PR's state
    from prs (set per test, {} for one never touched) or HTTP 500 for a PR in fail; each other call is kept as
    (path, body)."""

    def do_POST(self):
        length = int(self.headers.get("content-length") or 0)
        body = json.loads(self.rfile.read(length) or b"null")
        path, status, data = unquote(self.path), 200, b"{}"
        url = path[len("/restate/call/PR/"):-len("/get")]
        if not (path.startswith("/restate/call/PR/") and path.endswith("/get")):
            self.server.sent.append((path, body))
        elif url in self.server.fail:
            status, data = 500, b"boom"
        else:
            data = json.dumps(self.server.prs.get(url, {})).encode()
        self.send_response(status)
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


def stub(folder, name, body):
    path = Path(folder) / name
    path.write_text(body if body.startswith("#!") else "#!/bin/sh\n" + body + "\n")
    path.chmod(0o755)


def missed_wake(key, packet):
    """PR wakes holding key's record, missed: no session could take it."""
    return {key: {"packet": packet, "phase": "missed", "sent": {}, "read": {}, "backoff": {}}}


def iso(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Watchdog(unittest.TestCase):
    def setUp(self):
        t = self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, t)
        bin_ = t / "bin"
        bin_.mkdir()
        stub(bin_, "ledger", f'exec {sys.executable} -c "import sys; sys.path.insert(0, {str(ROOT)!r}); '
                             f'from cos.ledger.cli import main; sys.exit(main())" "$@"')
        stub(bin_, "rex-agents", f'cat {t}/workers.json')
        # rex --autostart=false block call -s <session> -b <block> <method>: that block's <method> file.
        stub(bin_, "rex", f'[ -e {t}/$7.$8 ] && exec cat {t}/$7.$8; exit 1')
        stub(bin_, "reason-network", REASON.format(t=t))
        self.restate = ThreadingHTTPServer(("127.0.0.1", 0), Restate)
        self.restate.prs, self.restate.sent, self.restate.fail = {}, [], set()
        threading.Thread(target=self.restate.serve_forever, daemon=True).start()
        self.addCleanup(self.restate.server_close)
        self.addCleanup(self.restate.shutdown)
        at = f"http://127.0.0.1:{self.restate.server_port}"
        env = mock.patch.dict(os.environ, {"COS_STATE": str(t / "state"), "PATH": f"{bin_}:{os.environ['PATH']}",
                                           "CLAUDE_CONFIG_DIR": str(t / "claude"), "HOME": str(t / "home"),
                                           "XDG_STATE_HOME": str(t / "xdg"),
                                           "COS_RESTATE_ADMIN": "http://127.0.0.1:9", "COS_RESTATE_INGRESS": at})
        env.start()
        self.addCleanup(env.stop)
        for k in ("LEDGER_DIR", "LEDGER_AS", "COS_LEAD_CONFIG", "CLAUDECODE", "REASON_NETWORK_AGENT",
                  "REASON_NETWORK_SESSION", *(h["env"] for h in identities.HARNESSES.values())):
            os.environ.pop(k, None)
        self.t = 1_000_000.0
        for p in (mock.patch.object(watchdog, "now", lambda: self.t),
                  mock.patch.object(effects, "REASON", str(bin_ / "reason-network"))):
            p.start()
            self.addCleanup(p.stop)
        self.dir = t / "state" / "cos-x"
        self.dir.mkdir(parents=True)
        self.ledger(("a", {}))
        (t / "workers.json").write_text(json.dumps({"workers": [
            {"name": "a", "owner": identities.owner_hash(CHIEF), "session": "s", "block": "b-a"}]}))
        (t / "b-a.process").write_text(json.dumps({"foreground": {
            "pid": PID, "name": "claude", "path": str(t / "home/.local/share/claude/versions/2.1.333")}}))
        self.online(SID, LEAD_AT)
        self.online("chief-1", CHIEF_AT)
        # The ledger's live chief: a Codex session in this test's own process, as its SessionStart hook records it.
        start = subprocess.run(["ps", "-o", "lstart=", "-p", str(os.getpid())], capture_output=True, text=True,
                               env=dict(os.environ, TZ="UTC", LC_ALL="C")).stdout.strip()
        (self.dir / "chief.json").write_text(json.dumps({"procs": [{"pid": os.getpid(), "start": start}],
                                                         "conv": "chief-1", "harness": "codex", "config": None}))
        self.log = t / "claude/projects/-wt" / f"{SID}.jsonl"
        self.log.parent.mkdir(parents=True)
        self.log.write_text("{}\n")

    def ledger(self, *tasks, asks=(), leads=None):
        """The ledger's tasks, each led by its namesake unless leads names another."""
        events = []

        def ev(kind, actor="driver", **f):
            events.append({"seq": len(events) + 1, "v": 3, "at": "2026-12-01T10:00:00Z", "actor": actor,
                           "kind": kind, **f})
        for task, fields in tasks:
            ev("new", task=task, title=f"Task {task}", lead=(leads or {}).get(task, task))
            ev("set", task=task, fields=dict({"state": "active", "owner": CHIEF, "lead_conversation": LEAD}, **fields))
        for a in asks:
            ev("ask", options=[], **a)
        (self.dir / "events.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events))

    def online(self, native, address):
        (self.tmp / f"who-{native}").write_text(json.dumps({"person": "me", "sessions": [
            {"is_me": True, "status": "online", "address": address, "since": 1}]}))

    def claude(self, status, quiet_s, waiting=None, wrote_s=None, agent_s=None, sid=SID):
        """The lead's Claude Code session: its registry's status unchanged quiet_s, its transcript last written wrote_s
        ago (quiet_s by default), and a background subagent's transcript agent_s ago (none by default)."""
        reg = {"pid": PID, "sessionId": sid, "status": status, "statusUpdatedAt": int((self.t - quiet_s) * 1000),
               "updatedAt": int((self.t - quiet_s) * 1000), "waitingFor": waiting, "kind": "interactive"}
        (self.tmp / "claude/sessions").mkdir(parents=True, exist_ok=True)
        (self.tmp / f"claude/sessions/{PID}.json").write_text(json.dumps(reg))
        at = self.t - (quiet_s if wrote_s is None else wrote_s)
        os.utime(self.log, (at, at))
        if agent_s is not None:
            agent = self.log.with_suffix("") / "subagents" / "agent-1.jsonl"
            agent.parent.mkdir(parents=True, exist_ok=True)
            agent.write_text("{}\n")
            os.utime(agent, (self.t - agent_s, self.t - agent_s))

    def rex(self, *records):
        """The lead pane's Rex status records, as (state, seconds ago, msg), the root first."""
        (self.tmp / "b-a.program_status").write_text(json.dumps({"records": [
            dict({"state": state, "updated_at": iso(self.t - ago_s), "msg": msg}, **({"id": f"c{i}"} if i else {}))
            for i, (state, ago_s, msg) in enumerate(records)]}))

    def tick(self, seconds=0, argv=("--auto",)):
        self.t += seconds
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(watchdog.main(list(argv)), 0)
        self.assertNotIn("failed", out.getvalue())
        return out.getvalue()

    def sent(self):
        f = self.tmp / "sent"
        return [tuple(line.split("\t", 1)) for line in f.read_text().splitlines()] if f.exists() else []

    def to(self):
        return [to for to, _ in self.sent()]

    def record(self):
        f = self.tmp / "state/.sessions/watchdog.json"
        return json.loads(f.read_text()) if f.exists() else {}

    def teammate_ask(self, since, lead="a"):
        """lead's `cos teammate ask` of reviewer, in flight since since in a process of its own: killing that process
        is the ask dying."""
        code = (f"import sys, time; sys.path.insert(0, {str(ROOT / 'cos/bin')!r}); import waiting\n"
                f"time.time = lambda: {since!r}\n"
                f"with waiting.hold({str(self.dir)!r}, 'reviewer', {lead!r}):\n"
                "    print('held', flush=True); time.sleep(600)")
        ask = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True)
        self.addCleanup(ask.stdout.close)
        self.addCleanup(ask.wait)
        self.addCleanup(ask.kill)
        self.assertEqual(ask.stdout.readline(), "held\n")
        return ask

    # Each class at its threshold, and nothing below it.

    def test_an_idle_lead_is_nudged_once_idle_4_minutes(self):
        self.claude("idle", 4 * MIN - 1)
        self.tick()
        self.assertEqual(self.sent(), [], "idle 3m59s")
        self.tick(1)
        self.assertEqual(self.to(), [LEAD_AT])
        self.assertIn("idle 4m", self.sent()[0][1])

    def test_an_idle_lead_counts_from_its_last_transcript_write(self):
        self.claude("idle", 20 * MIN, wrote_s=MIN)
        self.tick()
        self.assertEqual(self.sent(), [])
        self.tick(3 * MIN)
        self.assertEqual(self.to(), [LEAD_AT])

    def test_a_lead_waiting_on_a_prompt_goes_to_its_chief_after_150_s(self):
        self.claude("waiting", 149, waiting="permission prompt")
        self.tick()
        self.assertEqual(self.sent(), [], "waiting 149 s")
        self.tick(1)
        self.assertEqual(self.to(), [CHIEF_AT])
        self.assertIn("cos-x/a", self.sent()[0][1])
        self.assertIn("permission prompt", self.sent()[0][1])

    def test_a_busy_lead_with_no_transcript_or_subagent_write_for_30_min_goes_to_its_chief_with_the_evidence(self):
        self.claude("busy", 30 * MIN - 1)
        self.tick()
        self.assertEqual(self.sent(), [], "quiet 29m59s")
        self.tick(1)
        self.assertEqual(self.to(), [CHIEF_AT])
        self.assertIn("cos-x/a", self.sent()[0][1])
        self.assertIn("busy with no status change, transcript or subagent write for 30m", self.sent()[0][1])

    def test_a_lead_with_a_background_shell_and_no_write_for_30_min_goes_to_its_chief(self):
        self.claude("shell", 30 * MIN)
        self.tick()
        self.assertEqual(self.to(), [CHIEF_AT])
        self.assertIn("shell with no status change, transcript or subagent write for 30m", self.sent()[0][1])

    def test_a_recent_transcript_or_subagent_write_keeps_a_busy_lead_out(self):
        for wrote_s, agent_s in ((29 * MIN, None), (2 * 3600, 29 * MIN)):
            with self.subTest(wrote_s=wrote_s, agent_s=agent_s):
                self.claude("busy", 2 * 3600, wrote_s=wrote_s, agent_s=agent_s)
                self.tick()
                self.assertEqual(self.sent(), [])

    # One incident per task and generation.

    def test_a_second_tick_sends_nothing_again(self):
        self.claude("idle", 5 * MIN)
        self.tick()
        for _ in range(14):
            self.tick(MIN)
        self.assertEqual(self.to(), [LEAD_AT])

    def test_a_new_lead_conversation_starts_fresh(self):
        self.claude("idle", 5 * MIN)
        self.tick()
        self.assertEqual(self.to(), [LEAD_AT])
        new = "2ead2ead-2222-4333-8444-555555555555"
        self.ledger(("a", {"lead_conversation": f"claude-code:{new}"}))
        self.online(new, "me/lead-a2@m")
        self.claude("idle", 5 * MIN, sid=new)
        self.tick(MIN)
        self.assertEqual(self.to(), [LEAD_AT, "me/lead-a2@m"], "the new conversation gets its own nudge")

    # The 15-minute timer starts on confirmed delivery.

    def test_no_progress_15_minutes_after_a_delivery_goes_to_the_next_rung(self):
        self.claude("idle", 5 * MIN)
        self.tick()
        self.tick(14 * MIN)
        self.assertEqual(self.to(), [LEAD_AT], "delivered 14 minutes ago")
        self.tick(MIN)
        self.assertEqual(self.to(), [LEAD_AT, CHIEF_AT])
        self.tick(14 * MIN)
        self.assertEqual(self.to(), [LEAD_AT, CHIEF_AT])
        self.tick(MIN)
        self.assertEqual(self.to(), [LEAD_AT, CHIEF_AT, HUMAN])
        self.assertIn("cos-x/a", self.sent()[-1][1])
        for _ in range(3):
            self.tick(15 * MIN)
        self.assertEqual(len(self.sent()), 3, "a delivered pop-up is the last word until the incident clears")

    def test_a_queued_send_is_not_delivery_and_the_next_rung_gets_it_at_once(self):
        (self.tmp / "queued").write_text(LEAD_AT + "\n")
        self.claude("idle", 5 * MIN)
        self.tick()
        self.assertEqual(self.to(), [LEAD_AT, CHIEF_AT])
        self.tick(14 * MIN)
        self.assertEqual(self.to(), [LEAD_AT, CHIEF_AT], "the timer started at the chief's delivery")
        self.tick(MIN)
        self.assertEqual(self.to(), [LEAD_AT, CHIEF_AT, HUMAN])

    def test_no_reason_address_is_not_delivery(self):
        (self.tmp / f"who-{SID}").unlink()
        (self.tmp / "who-chief-1").unlink()
        self.claude("idle", 5 * MIN)
        self.tick()
        self.assertEqual(self.to(), [HUMAN], "neither the lead nor its chief has an address: the pop-up goes at once")

    def test_a_failed_pop_up_is_sent_again_next_tick(self):
        (self.tmp / "popup-fails").touch()
        self.claude("waiting", 10 * MIN, waiting="permission prompt")
        (self.tmp / "queued").write_text(CHIEF_AT + "\n")
        self.tick()
        self.assertEqual(self.to(), [CHIEF_AT, HUMAN])
        (self.tmp / "popup-fails").unlink()
        self.tick(MIN)
        self.assertEqual(self.to(), [CHIEF_AT, HUMAN, HUMAN])
        self.tick(MIN)
        self.assertEqual(self.to(), [CHIEF_AT, HUMAN, HUMAN])

    def test_a_reason_failure_keeps_its_rung_and_is_tried_again_next_tick(self):
        self.claude("idle", 5 * MIN)
        (self.tmp / "who-fails").write_text(SID + "\n")
        self.tick()
        self.assertEqual(self.sent(), [], "the lead's address cannot be read: its chief and the human are not told")
        (self.tmp / "who-fails").unlink()
        (self.tmp / "send-fails").write_text(LEAD_AT + "\n")
        self.tick(MIN)
        self.assertEqual(self.to(), [LEAD_AT], "the send failed: the lead's still")
        (self.tmp / "send-fails").unlink()
        self.tick(MIN)
        self.assertEqual(self.to(), [LEAD_AT, LEAD_AT])
        self.tick(14 * MIN)
        self.assertEqual(self.to(), [LEAD_AT, LEAD_AT], "the 15 minutes count from the delivery")
        self.tick(MIN)
        self.assertEqual(self.to(), [LEAD_AT, LEAD_AT, CHIEF_AT])

    def test_a_chief_that_cannot_be_read_keeps_the_chief_rung(self):
        (self.tmp / "queued").write_text(LEAD_AT + "\n")
        (self.tmp / "who-fails").write_text("chief-1\n")
        self.claude("idle", 5 * MIN)
        self.tick()
        self.assertEqual(self.to(), [LEAD_AT], "the lead is queued and its chief cannot be read: no pop-up")
        (self.tmp / "who-fails").unlink()
        self.tick(MIN)
        self.assertEqual(self.to(), [LEAD_AT, CHIEF_AT])

    def test_a_chief_is_unreachable_only_when_each_of_its_conversations_is(self):
        native = "c41ef000-2222-4333-8444-555555555555"  # a Claude Code chief in this process too, read first
        (self.tmp / "claude/sessions").mkdir(parents=True)
        (self.tmp / f"claude/sessions/{os.getpid()}.json").write_text(json.dumps({"pid": os.getpid(),
                                                                                  "sessionId": native}))
        (self.tmp / "who-fails").write_text(native + "\n")
        (self.tmp / "queued").write_text(f"{LEAD_AT}\n{CHIEF_AT}\n")
        self.claude("idle", 5 * MIN)
        self.tick()
        self.assertEqual(self.to(), [LEAD_AT, CHIEF_AT], "one chief conversation unknown, the other queued: no pop-up")
        (self.tmp / "queued").write_text(LEAD_AT + "\n")
        self.tick(MIN)
        self.assertEqual(self.to(), [LEAD_AT, CHIEF_AT, CHIEF_AT], "the other delivered: the chief is told")
        self.tick(14 * MIN)
        self.assertEqual(len(self.sent()), 3)

    # Cleared on progress.

    def test_progress_clears_the_incident_and_an_idle_lead_after_its_nudge_goes_to_its_chief(self):
        self.claude("idle", 5 * MIN)
        self.tick()
        self.claude("busy", 0)  # the nudge woke it
        self.tick(MIN)
        self.claude("idle", 0)
        self.tick(3 * MIN)
        self.assertEqual(self.to(), [LEAD_AT])
        self.tick(MIN)
        self.assertEqual(self.to(), [LEAD_AT, CHIEF_AT], "one nudge per conversation: the next idle spell is the chief's")

    def test_progress_after_the_chief_is_told_sends_no_more(self):
        self.claude("busy", 30 * MIN)
        self.tick()
        for _ in range(3):
            self.claude("busy", 0)  # each write moves it on
            self.tick(15 * MIN)
        self.assertEqual(self.to(), [CHIEF_AT])

    # Scope.

    def test_an_open_ask_from_the_lead_suppresses_it(self):
        self.ledger(("a", {}), asks=[{"actor": "a", "task": None, "to": "driver", "text": "a: QUESTION: which port?"}])
        self.claude("idle", 30 * MIN)
        self.tick()
        self.tick(30 * MIN)
        self.assertEqual(self.sent(), [])
        self.ledger(("a", {}), asks=[{"actor": "b", "task": None, "to": "driver", "text": "b: QUESTION: why?"}])
        self.tick(MIN)
        self.assertEqual(self.to(), [LEAD_AT], "another lead's ask is not this one's")

    def test_an_open_item_on_the_lead_task_or_to_the_lead_suppresses_it(self):
        self.claude("idle", 30 * MIN)
        for ask in ({"actor": "driver", "task": "a", "to": "human", "text": "a: which port?"},  # its chief passed it on
                    {"actor": "human", "task": "a", "to": "a", "text": "approve"},  # a decision not yet delivered
                    {"actor": "driver", "task": None, "to": "a", "text": "which port?"}):
            with self.subTest(ask):
                self.ledger(("a", {}), asks=[ask])
                self.tick(MIN)
                self.assertEqual(self.sent(), [])
        self.ledger(("a", {}), ("b", {}), asks=[{"actor": "driver", "task": "b", "to": "human", "text": "b asks"}])
        self.tick(MIN)
        self.assertEqual(self.to(), [LEAD_AT], "another task's item is not this lead's")

    def test_a_task_with_a_pr_a_wait_for_or_not_active_is_out_of_scope(self):
        self.claude("idle", 30 * MIN)
        for fields in ({"pr": "https://github.com/o/r/pull/7"}, {"wait_for": "b"}, {"state": "blocked", "wait_for": "b"},
                       {"state": "review"}, {"state": "blocked"}, {"state": "done"}):
            with self.subTest(fields):
                self.ledger(("a", fields), ("b", {"state": "done"}))
                self.tick(MIN)
                self.assertEqual(self.sent(), [])

    def test_a_lead_waiting_on_a_teammate_is_left_alone_for_an_hour(self):
        self.claude("busy", 40 * MIN)  # a `cos teammate ask` in the foreground: no write while it waits
        self.teammate_ask(self.t - 40 * MIN)
        self.tick()
        self.assertEqual(self.sent(), [])
        self.assertIn("cos-x/a: waiting on reviewer since 13:06Z (queue 0)\n", self.tick(argv=()))
        self.tick(20 * MIN - 1)
        self.assertEqual(self.sent(), [])
        self.tick(1)
        self.assertEqual(self.to(), [CHIEF_AT], "an hour on, the wait silences nothing")

    def test_a_lead_whose_teammate_ask_died_or_is_another_leads_is_watched(self):
        self.claude("busy", 40 * MIN)
        ask = self.teammate_ask(self.t - 10 * MIN)
        self.teammate_ask(self.t - 10 * MIN, lead="b")
        self.tick()
        self.assertEqual(self.sent(), [])
        ask.send_signal(signal.SIGKILL)
        ask.wait()
        self.tick(MIN)
        self.assertEqual(self.to(), [CHIEF_AT])

    def test_a_wait_silences_the_task_its_lead_runs_not_the_task_named_like_its_lead(self):
        # login is led by a, whose pane this is; the task a is led by bea, which runs no pane here.
        self.ledger(("login", {}), ("a", {}), leads={"login": "a", "a": "bea"})
        self.claude("busy", 40 * MIN)
        by_lead = self.teammate_ask(self.t - 10 * MIN)
        self.teammate_ask(self.t - 10 * MIN, lead="login")  # login's id, which names no lead
        self.tick()
        self.assertEqual(self.sent(), [])
        by_lead.send_signal(signal.SIGKILL)
        by_lead.wait()
        self.tick(MIN)
        self.assertEqual(self.to(), [CHIEF_AT])

    def test_a_lead_that_exited_cleanly_or_has_no_single_pane_is_out_of_scope(self):
        self.claude("idle", 30 * MIN)
        end = self.tmp / "state/.sessions/ended" / LEAD
        end.parent.mkdir(parents=True)
        end.write_text("prompt_input_exit")
        self.tick()
        end.unlink()
        (self.tmp / "workers.json").write_text(json.dumps({"workers": []}))
        self.tick(MIN)
        self.assertEqual(self.sent(), [])

    def test_out_of_scope_clears_the_incident_and_an_ended_task_drops_its_record(self):
        self.claude("busy", 30 * MIN)
        self.tick()
        self.ledger(("a", {"pr": "https://github.com/o/r/pull/7"}))
        self.tick(MIN)
        self.assertIsNone(self.record()["cos-x/a"]["incident"])
        self.ledger(("a", {"state": "done"}))
        self.tick(MIN)
        self.assertNotIn("cos-x/a", self.record())

    def test_a_ledger_that_is_gone_drops_its_records(self):
        self.claude("busy", 30 * MIN)
        self.tick()
        self.assertIn("cos-x/a", self.record())
        shutil.rmtree(self.dir)
        self.tick(MIN)
        self.assertEqual(self.record(), {})

    def test_an_unreadable_pane_keeps_its_incident(self):
        self.claude("busy", 30 * MIN)
        self.tick()
        (self.tmp / "b-a.process").unlink()
        self.tick(MIN)
        self.assertEqual(self.record()["cos-x/a"]["incident"]["rung"], "chief")
        self.tick(14 * MIN)
        self.assertEqual(self.to(), [CHIEF_AT], "no decision while it cannot be read")

    def test_a_lead_that_raises_is_skipped_and_the_rest_of_its_ledger_runs(self):
        self.claude("busy", 30 * MIN)
        self.tick()
        kept = self.record()["cos-x/a"]
        reg = self.tmp / f"claude/sessions/{PID}.json"
        reg.write_text(json.dumps(dict(json.loads(reg.read_text()), statusUpdatedAt="soon")))  # not a number
        self.ledger(("a", {}), ("b", {"lead_conversation": "codex:lead-b"}))
        (self.tmp / "workers.json").write_text(json.dumps({"workers": [
            {"name": n, "owner": identities.owner_hash(CHIEF), "session": "s", "block": f"b-{n}"} for n in "ab"]}))
        (self.tmp / "b-b.program_status").write_text(json.dumps({"records": [
            {"state": "idle", "updated_at": iso(self.t - 5 * MIN), "msg": "done"}]}))
        self.online("lead-b", "me/lead-b@m")
        self.t += MIN
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(watchdog.main(["--auto"]), 0)
        self.assertEqual(self.to(), [CHIEF_AT, "me/lead-b@m"], "b, after a, is still nudged")
        self.assertRegex(out.getvalue(), r"(?m)^cos-x/a: .*TypeError")
        self.assertEqual(self.record()["cos-x/a"], kept)

    def test_another_session_in_the_lead_pane_decides_nothing(self):
        self.claude("busy", 30 * MIN)
        self.tick()
        self.claude("idle", 30 * MIN, sid="c1ea2ed0-2222-4333-8444-555555555555")  # a /clear, or a fresh claude
        self.tick(15 * MIN)
        self.assertEqual(self.to(), [CHIEF_AT], "the task's lead is not the session in its pane")
        self.assertEqual(self.record()["cos-x/a"]["incident"]["kind"], "quiet")

    # Other harnesses, from Rex.

    def test_a_codex_lead_is_read_from_its_rex_pane(self):
        self.ledger(("a", {"lead_conversation": "codex:lead-x"}))
        self.online("lead-x", "me/codex-lead@m")
        (self.tmp / "b-a.process").unlink()
        self.rex(("idle", 4 * MIN - 1, "done"))
        self.tick()
        self.assertEqual(self.sent(), [])
        self.tick(1)
        self.assertEqual(self.to(), ["me/codex-lead@m"])
        self.rex(("blocked", 150, "approve Bash: touch x"))
        self.tick(MIN)
        self.assertEqual(self.to(), ["me/codex-lead@m", CHIEF_AT])
        self.assertIn("approve Bash: touch x", self.sent()[-1][1])
        self.rex(("working", 30 * MIN, "1 shell still running"), ("working", 30 * MIN, None))
        self.tick(MIN)
        self.assertEqual(self.to(), ["me/codex-lead@m", CHIEF_AT, CHIEF_AT])
        for _ in range(16):
            self.rex(("working", 40 * MIN, "1 shell still running"), ("working", 0, None))  # its shell reports
            self.tick(MIN)
        self.assertEqual(len(self.sent()), 3, "a child record's update is progress")

    def test_a_rex_lead_in_error_goes_to_its_chief_after_150_s(self):
        self.ledger(("a", {"lead_conversation": "codex:lead-x"}))
        self.online("lead-x", "me/codex-lead@m")
        (self.tmp / "b-a.process").unlink()
        self.rex(("error", 149, "stream disconnected before completion"))
        self.tick()
        self.assertEqual(self.sent(), [], "error 149 s")
        self.tick(1)
        self.assertEqual(self.to(), [CHIEF_AT])
        self.assertIn("error in its pane (stream disconnected before completion) for 2m", self.sent()[0][1])

    # Open tasks with a PR: each one's PR object lists its lead, and a wake no live session takes reaches the chief.

    PR = "https://github.com/o/r/pull/7"

    def pr_task(self, **state):
        """Task a holding PR 7, whose PR object holds state (none at all by default)."""
        self.ledger(("a", {"pr": self.PR, "worktree": str(self.tmp / "wt")}))
        self.restate.prs[self.PR] = state

    def read(self, state="OPEN", flags=(), sha="a" * 40):
        """PR.last: the poller's last read of PR 7, a minute ago."""
        return {"url": self.PR, "state": state, "sha": sha, "flags": list(flags),
                "wake_key": f"{sha}/{'+'.join(flags)}/", "read_at": iso(self.t - MIN)}

    def subscribes(self):
        return [(path, body) for path, body in self.restate.sent if path.endswith("/subscribe")]

    def inbox(self):
        out = subprocess.run(["ledger", "inbox", "--all", "--json"], capture_output=True, text=True, check=True,
                             env=dict(os.environ, LEDGER_DIR=str(self.dir))).stdout
        return [i for i in json.loads(out) if i.get("key")]

    def items(self):
        """The ledger's open inbox items that carry a key: (to, key, status)."""
        return [(i["to"], i["key"], i["status"]) for i in self.inbox()]

    def item_numbers(self):
        return [i["n"] for i in self.inbox()]

    def orphan(self, wake):
        """The key of PR 7's orphan item for wake."""
        return "orphan:" + hashlib.sha256(f"{self.PR}\n{wake}".encode()).hexdigest()[:16]

    def test_a_pr_its_pr_object_does_not_list_the_lead_of_gets_one_subscribe(self):
        (self.tmp / "state/machine.json").write_text(json.dumps({"reason": "m", "person": "me"}))
        self.pr_task()  # never read: its lead's push was not seen
        out = self.tick()
        wt = str(self.tmp / "wt")
        self.assertEqual(self.subscribes(), [(f"/restate/send/PR/{self.PR}/subscribe", {"sub": {
            "conv": LEAD, "address": LEAD_AT, "worktree": wt, "via": "ledger", "person": "me", "pane": "b-a",
            "cwd": os.path.realpath(wt)}, "take": False})])
        self.assertIn(f"cos-x/a: {self.PR} lists no entry for its lead: subscribed it", out)
        self.restate.prs[self.PR] = dict(subscribers=[{"conv": "claude-code:other"}, {"conv": LEAD}])
        self.tick(MIN)
        self.assertEqual(len(self.subscribes()), 1, "listed now: nothing more")
        self.assertEqual((self.sent(), self.items()), ([], []))

    def test_a_lead_listed_in_any_status_an_ended_pr_or_an_ended_task_gets_no_subscribe(self):
        for state in ({"subscribers": [{"conv": LEAD, "status": "declined"}]},
                      {"subscribers": [{"conv": LEAD, "status": "offline", "offline": {"why": "no ack", "at": "x"}}]},
                      {"last": self.read(state="MERGED")}, {"last": self.read(state="CLOSED")}):
            with self.subTest(state):
                self.pr_task(**state)
                self.tick(MIN)
        self.ledger(("a", {"pr": self.PR, "state": "done"}))
        self.restate.prs.clear()
        self.tick(MIN)
        self.assertEqual((self.restate.sent, self.sent(), self.items()), ([], [], []))

    def test_a_missed_wake_files_one_item_for_the_chief_and_rings_it_once_per_wake_key(self):
        missed = "b" * 40 + "/conflict/"
        gone = {"conv": LEAD, "status": "offline", "offline": {"why": "no ack", "at": "x"}}
        self.pr_task(last=self.read(flags=("conflict",), sha="b" * 40), subscribers=[gone],
                     wakes=missed_wake(missed, "WAKE conflict"))
        self.tick()
        self.assertEqual(self.items(), [("driver", self.orphan(missed), "open")])
        self.assertEqual(self.to(), [CHIEF_AT])
        text = self.sent()[0][1]
        for part in (self.PR, "needs conflict", f"wake {missed}", "cos-x/a", f"claude --resume {SID}", f"cos watch {self.PR} --take"):
            self.assertIn(part, text)
        self.tick(MIN)
        n = self.item_numbers()[0]
        subprocess.run(["ledger", "answer", str(n), "on it"], check=True, capture_output=True,
                       env=dict(os.environ, LEDGER_DIR=str(self.dir)))
        self.tick(MIN)
        self.assertEqual((self.items(), self.to()), ([], [CHIEF_AT]), "answered, that key is not filed or rung again")
        again = "c" * 40 + "/conflict/"
        self.restate.prs[self.PR] = dict(last=self.read(flags=("conflict",), sha="c" * 40), subscribers=[gone],
                                         wakes=missed_wake(again, "WAKE conflict"))
        self.tick(MIN)
        self.assertEqual(self.items()[-1], ("driver", self.orphan(again), "open"))
        self.assertEqual(self.to(), [CHIEF_AT, CHIEF_AT])
        self.assertEqual(self.restate.sent, [])

    def test_a_missed_wake_the_pr_has_moved_past_files_nothing(self):
        # The missed conflict, then a read of a new head whose wake waits to settle.
        gone = {"conv": LEAD, "status": "offline", "offline": {"why": "no ack", "at": "x"}}
        self.pr_task(last=self.read(flags=("ci-failed",), sha="c" * 40), subscribers=[gone],
                     wakes=missed_wake("b" * 40 + "/conflict/", "WAKE conflict"))
        self.tick()
        self.assertEqual((self.items(), self.sent()), ([], []))

    def test_an_earlier_builds_missed_wake_the_pr_has_moved_past_files_nothing(self):
        gone = {"conv": LEAD, "status": "offline", "offline": {"why": "no ack", "at": "x"}}
        self.pr_task(last=self.read(flags=("ci-failed",), sha="c" * 40), subscribers=[gone],
                     missed={"key": "b" * 40 + "/conflict/", "packet": "WAKE conflict"})
        self.tick()
        self.assertEqual((self.items(), self.sent()), ([], []))

    def test_a_missed_wake_is_not_filed_while_its_lead_waits_on_a_teammate(self):
        missed = "b" * 40 + "/conflict/"
        gone = {"conv": LEAD, "status": "offline", "offline": {"why": "no ack", "at": "x"}}
        self.pr_task(last=self.read(flags=("conflict",), sha="b" * 40), subscribers=[gone],
                     wakes=missed_wake(missed, "WAKE conflict"))
        ask = self.teammate_ask(self.t - 10 * MIN)
        self.tick()
        self.assertEqual((self.items(), self.sent()), ([], []))
        ask.send_signal(signal.SIGKILL)
        ask.wait()
        self.tick(MIN)
        self.assertEqual(self.items(), [("driver", self.orphan(missed), "open")])
        self.assertEqual(self.to(), [CHIEF_AT])

    def test_a_task_with_no_lead_is_not_silenced_by_the_wait_of_a_lead_named_like_it(self):
        # The task a is the chief's own; a, login's lead, asks the reviewer.
        missed = "b" * 40 + "/conflict/"
        self.ledger(("login", {}), ("a", {"lead": "", "lead_conversation": "", "pr": self.PR}), leads={"login": "a"})
        self.restate.prs[self.PR] = dict(last=self.read(flags=("conflict",), sha="b" * 40),
                                         subscribers=[{"conv": CHIEF, "status": "offline", "via": "watch"}],
                                         wakes=missed_wake(missed, "WAKE conflict"))
        self.teammate_ask(self.t - 10 * MIN)
        dry = self.tick(argv=())
        self.assertIn("cos-x/login: waiting on reviewer", dry)
        self.assertNotIn("cos-x/a: waiting", dry)
        self.tick()
        self.assertEqual((self.items(), self.to()), ([("driver", self.orphan(missed), "open")], [CHIEF_AT]))

    def test_a_flagged_pr_whose_lead_has_no_live_pane_goes_to_the_chief(self):
        last = self.read(flags=("review-threads",))
        # Delivered to its lead before it died: the key stays delivered, so the PR never sets missed.
        self.pr_task(last=last, subscribers=[{"conv": LEAD}], delivered={last["wake_key"]: LEAD})
        self.tick()
        self.assertEqual(self.sent(), [], "its lead's pane is live")
        (self.tmp / "workers.json").write_text(json.dumps({"workers": []}))
        self.tick(MIN)
        self.assertEqual(self.items(), [("driver", self.orphan(last["wake_key"]), "open")])
        self.assertEqual(self.to(), [CHIEF_AT])
        self.assertIn("needs review-threads", self.sent()[0][1])
        self.tick(MIN)
        self.restate.prs[self.PR] = dict(last=self.read(sha="d" * 40), subscribers=[{"conv": LEAD}])
        self.tick(MIN)
        self.assertEqual((len(self.items()), self.to()), (1, [CHIEF_AT]), "told once; a PR with no flags needs no one")

    def test_a_ready_pr_whose_lead_has_no_live_pane_goes_to_the_chief_once_per_head(self):
        ready = dict(self.read(), ready=True)
        self.pr_task(last=ready, subscribers=[{"conv": LEAD}])
        self.tick()
        self.assertEqual(self.sent(), [], "its lead's pane is live")
        (self.tmp / "workers.json").write_text(json.dumps({"workers": []}))
        self.tick(MIN)
        self.assertEqual(self.items(), [("driver", self.orphan(ready["wake_key"]), "open")])
        self.assertEqual(self.to(), [CHIEF_AT])
        self.assertIn(f"{self.PR} is ready to merge and its lead has no live pane", self.sent()[0][1])
        self.tick(MIN)
        self.assertEqual(self.to(), [CHIEF_AT], "once per head")

    def test_a_task_with_no_lead_is_the_chiefs_and_never_reads_as_a_gone_lead(self):
        # The chief's own task (ledger new with no --lead): no lead, no lead conversation, no pane of its own. The
        # rex-agents record of a former lead named after it stays, and is not its lead.
        (self.tmp / "workers.json").write_text(json.dumps({"workers": []}))
        former = self.tmp / "xdg/rex-agents/workers" / identities.owner_hash(CHIEF) / "a.json"
        former.parent.mkdir(parents=True)
        former.write_text(json.dumps({"kind": "claude", "id": SID}))
        mine = {"lead": "", "lead_conversation": ""}
        self.ledger(("a", mine))
        self.assertEqual((self.tick(), self.sent()), ("", []), "no PR: no lead to watch")
        self.ledger(("a", dict(mine, pr=self.PR)))
        watch = {"conv": CHIEF, "status": "active", "via": "watch"}
        self.restate.prs[self.PR] = dict(last=dict(self.read(), ready=True), subscribers=[watch])
        self.tick(MIN)
        self.assertEqual((self.items(), self.sent(), self.subscribes()), ([], [], []), "ready: no lead to be gone")
        missed = "b" * 40 + "/conflict/"
        self.restate.prs[self.PR] = dict(last=self.read(flags=("conflict",), sha="b" * 40),
                                         subscribers=[dict(watch, status="offline")],
                                         wakes=missed_wake(missed, "WAKE conflict"))
        self.tick(MIN)
        self.assertEqual((self.items(), self.to()), ([("driver", self.orphan(missed), "open")], [CHIEF_AT]))
        self.assertEqual(self.sent()[0][1], f"cos watchdog: {self.PR} needs conflict and no session can take its wake "
                                            f"(task cos-x/a, wake {missed}). Take the PR: cos watch {self.PR} --take.")

    def test_a_wake_another_active_subscriber_owns_is_no_orphan(self):
        last, other = self.read(flags=("conflict",)), {"conv": "codex:other", "status": "active"}
        self.pr_task(last=last, owner="codex:other", subscribers=[{"conv": LEAD}, other])
        (self.tmp / "workers.json").write_text(json.dumps({"workers": []}))  # its lead's pane is gone
        self.tick()
        self.assertEqual((self.sent(), self.items()), ([], []), "another session holds the wake")
        self.restate.prs[self.PR] = dict(last=last, owner="codex:other",
                                         subscribers=[{"conv": LEAD}, dict(other, status="offline")])
        self.tick(MIN)
        self.assertEqual((self.items(), self.to()), ([("driver", self.orphan(last["wake_key"]), "open")], [CHIEF_AT]))

    def test_two_wake_keys_on_one_head_file_one_item_each(self):
        sha, gone = "b" * 40, {"conv": LEAD, "status": "offline", "offline": {"why": "no ack", "at": "x"}}
        threads = sha + "/review-threads/" + ",".join(f"thread-{i}" for i in range(20))  # past 128 characters
        self.pr_task()
        for wake in (threads + ",x", threads + ",y"):
            self.restate.prs[self.PR] = dict(last=dict(self.read(flags=("review-threads",), sha=sha), wake_key=wake),
                                             subscribers=[gone], wakes=missed_wake(wake, "WAKE review-threads"))
            self.tick(MIN)
        self.assertEqual(self.items(), [("driver", self.orphan(threads + ",x"), "open"),
                                        ("driver", self.orphan(threads + ",y"), "open")])
        self.assertEqual(self.to(), [CHIEF_AT, CHIEF_AT])
        self.assertIn(f"wake {threads},y", self.sent()[1][1])

    def test_a_ring_reason_fails_is_tried_again_while_its_item_is_open(self):
        gone = {"conv": LEAD, "status": "offline", "offline": {"why": "no ack", "at": "x"}}

        def missed(sha):
            self.restate.prs[self.PR] = dict(last=self.read(flags=("conflict",), sha=sha), subscribers=[gone],
                                             wakes=missed_wake(f"{sha}/conflict/", "WAKE conflict"))
        self.pr_task()
        missed("b" * 40)
        (self.tmp / "send-fails").write_text(CHIEF_AT + "\n")
        self.assertIn("its chief unknown, tried again next pass", self.tick())
        (self.tmp / "send-fails").unlink()
        self.assertIn("told its chief", self.tick(MIN))
        self.tick(MIN)
        self.assertEqual((len(self.items()), self.to()), (1, [CHIEF_AT, CHIEF_AT]), "one item; rung until delivered")
        missed("c" * 40)
        (self.tmp / "send-fails").write_text(CHIEF_AT + "\n")
        self.tick(MIN)
        n = self.item_numbers()[-1]
        subprocess.run(["ledger", "answer", str(n), "on it"], check=True, capture_output=True,
                       env=dict(os.environ, LEDGER_DIR=str(self.dir)))
        (self.tmp / "send-fails").unlink()
        self.tick(MIN)
        self.assertEqual((len(self.items()), self.to()), (1, [CHIEF_AT] * 3), "answered: not filed or rung again")

    def test_the_pr_pass_needs_only_the_ingress(self):
        # Every machine but the orchestrator: no admin API (COS_RESTATE_ADMIN is a closed port here), only the ingress.
        missed = "b" * 40 + "/conflict/"
        self.pr_task(last=self.read(flags=("conflict",), sha="b" * 40), subscribers=[{"conv": LEAD}],
                     wakes=missed_wake(missed, "WAKE conflict"))
        self.tick()
        self.assertEqual((self.items(), self.to()), ([("driver", self.orphan(missed), "open")], [CHIEF_AT]))

    def test_a_pr_read_that_fails_prints_one_line_and_the_other_tasks_run(self):
        missed, other = "b" * 40 + "/conflict/", "https://github.com/o/r/pull/8"
        self.ledger(("p", {"pr": other}), ("a", {"pr": self.PR}))
        self.restate.fail.add(other)
        self.restate.prs[self.PR] = dict(last=self.read(flags=("conflict",), sha="b" * 40), subscribers=[{"conv": LEAD}],
                                         wakes=missed_wake(missed, "WAKE conflict"))
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(watchdog.main(["--auto"]), 0)
        lines = [line for line in out.getvalue().splitlines() if "failed" in line]
        self.assertEqual(len(lines), 1, out.getvalue())
        self.assertTrue(lines[0].startswith("cos-x/p: PR check failed: Error: POST "), lines[0])
        self.assertIn("HTTP 500", lines[0])
        self.assertEqual((self.items(), self.to()), ([("driver", self.orphan(missed), "open")], [CHIEF_AT]))

    def test_an_unreachable_restate_skips_each_pr_task_with_one_line(self):
        self.restate.shutdown()
        self.restate.server_close()
        self.claude("idle", 5 * MIN)
        self.ledger(("a", {}), ("p", {"pr": self.PR}))
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(watchdog.main(["--auto"]), 0)
        lines = [line for line in out.getvalue().splitlines() if "failed" in line]
        self.assertEqual(len(lines), 1, out.getvalue())
        self.assertTrue(lines[0].startswith("cos-x/p: PR check failed: Error: POST "), lines[0])
        self.assertEqual(self.to(), [LEAD_AT], "the no-PR lead is still watched")

    def test_cos_watchdog_prints_the_pr_follow_up_and_writes_and_sends_nothing(self):
        self.pr_task()
        out = self.tick(argv=())
        self.assertIn(f"cos-x/a: {self.PR} lists no entry for its lead: would subscribe it", out)
        last = self.read(flags=("conflict",))
        self.pr_task(last=last, subscribers=[{"conv": LEAD}], wakes=missed_wake(last["wake_key"], "WAKE conflict"))
        out = self.tick(argv=())
        self.assertIn(f"cos-x/a: {self.PR} needs conflict and no session can take its wake: "
                      "would file it for its chief and ring it", out)
        self.assertEqual((self.restate.sent, self.sent(), self.items()), ([], [], []))

    # Read-only.

    def test_cos_watchdog_prints_what_auto_would_do_and_writes_and_sends_nothing(self):
        self.claude("busy", 30 * MIN)
        out = self.tick(argv=())
        self.assertIn("cos-x/a: quiet", out)
        self.assertIn("would tell its chief", out)
        self.assertEqual(self.sent(), [])
        self.assertFalse((self.tmp / "state/.sessions").exists(), "no record, no lock")
        self.tick()
        out = self.tick(MIN, argv=())
        self.assertIn("told its chief 1m ago", out)
        self.assertEqual(self.to(), [CHIEF_AT])

    def test_a_lead_on_an_account_no_variable_names_is_read(self):
        # A lead on ~/.claude-work, which cos start --account work launches: watchdog's process names no such dir.
        (self.tmp / "home").mkdir(exist_ok=True)
        (self.tmp / "home/.claude-work").symlink_to(self.tmp / "claude")
        (self.tmp / "claude/.claude.json").write_text("{}")
        os.environ.pop("CLAUDE_CONFIG_DIR")
        self.claude("busy", 30 * MIN)
        out = self.tick(argv=())
        self.assertIn("cos-x/a: quiet", out)
        self.assertIn("would tell its chief", out)

    def test_bad_usage(self):
        for argv in (["--bogus"], ["--auto", "--auto"], ["x"]):
            with redirect_stderr(io.StringIO()) as err:
                self.assertEqual(watchdog.main(argv), 2, argv)
            self.assertEqual(err.getvalue(), "usage: cos watchdog [--auto]\n")
        self.assertEqual(self.sent(), [])


if __name__ == "__main__":
    unittest.main()
